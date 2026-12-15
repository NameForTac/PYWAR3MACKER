# -*- coding: utf-8 -*-
"""蓝图节点编辑器全面回归测试：Schema、编译器作用域隔离、新节点运行时执行与 Qt6 离屏交互测试。"""
from __future__ import annotations

import ast
import math
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from war3py_studio.blueprint import (
    BUILTIN_BLUEPRINT_TEMPLATES,
    NODE_DEFS,
    clear_custom_nodes,
    compile_and_write_blueprint,
    compile_blueprint,
    create_blueprint_template,
    ensure_trigger_init_imports_blueprints,
    ensure_war3_api_loaded,
    find_compatible_pin,
    get_war3_node_defs,
    import_python_function_as_custom_node,
    is_pin_type_compatible,
    is_trigger_init_wired,
    load_blueprint_file,
    load_custom_nodes_for_project,
    make_comment_instance,
    make_edge_instance,
    make_node_instance,
    register_custom_node,
    save_blueprint_file,
    save_custom_nodes_for_project,
    simulate_blueprint,
)


class _MockBus:
    def __init__(self) -> None:
        self.handlers: dict[str, list] = {}

    def on(self, name: str, fn):
        self.handlers.setdefault(name, []).append(fn)

        class _Sub:
            def remove(self_sub):
                if fn in self.handlers.get(name, []):
                    self.handlers[name].remove(fn)

        return _Sub()

    def emit(self, name: str, *args, **kwargs):
        for fn in list(self.handlers.get(name, [])):
            fn(*args, **kwargs)


class _MockPlayer:
    _pool: dict[int, "_MockPlayer"] = {}

    def __init__(self, pid: int) -> None:
        self.id = pid
        self.gold = 0
        self.lumber = 0
        self.messages: list[tuple[str, float]] = []

    @classmethod
    def get(cls, pid: int) -> "_MockPlayer":
        if pid not in cls._pool:
            cls._pool[pid] = cls(pid)
        return cls._pool[pid]

    @classmethod
    def local(cls) -> "_MockPlayer":
        return cls.get(0)

    def add_gold(self, delta: int) -> int:
        self.gold += int(delta)
        return self.gold

    def send_message(self, text: str, duration: float = 8.0) -> None:
        self.messages.append((text, duration))


class _MockUnit:
    created: list[tuple] = []

    def __init__(self, owner: _MockPlayer, unit_id: str = "hfoo", alive: bool = True, x: float = 0.0, y: float = 0.0) -> None:
        self.owner = owner
        self.type_code = unit_id
        self._alive = alive
        self.is_destroyed = False
        self.x = x
        self.y = y

    def is_alive(self) -> bool:
        return self._alive and not self.is_destroyed

    def get_position(self) -> tuple[float, float]:
        return (self.x, self.y)

    def set_xy(self, x: float, y: float) -> None:
        self.x = float(x)
        self.y = float(y)

    @classmethod
    def create(cls, player, unit_id, x, y, facing=270.0):
        u = cls(player, unit_id, x=x, y=y)
        cls.created.append((player.id, unit_id, x, y, facing))
        return u


class _MockFloatingText:
    def __init__(self) -> None:
        self.records: list[tuple] = []

    def spawn_on_unit(self, unit, text: str, style: str = "info") -> None:
        self.records.append((unit, text, style))


class BlueprintCompilerTests(unittest.TestCase):
    def test_pin_compatibility_and_find_compatible_pin(self) -> None:
        self.assertTrue(is_pin_type_compatible("exec", "exec"))
        self.assertFalse(is_pin_type_compatible("exec", "int"))
        self.assertFalse(is_pin_type_compatible("int", "exec"))
        self.assertTrue(is_pin_type_compatible("int", "float"))
        self.assertTrue(is_pin_type_compatible("float", "int"))
        self.assertTrue(is_pin_type_compatible("int", "str"))
        self.assertTrue(is_pin_type_compatible("unit", "any"))
        self.assertFalse(is_pin_type_compatible("unit", "player"))

        # 从输出 unit 引脚拖出时，应能匹配 get_unit_pos 的 unit 输入
        p = find_compatible_pin(NODE_DEFS["get_unit_pos"], source_pin_type="unit", source_is_input=False)
        self.assertIsNotNone(p)
        assert p is not None
        self.assertEqual(p.name, "unit")

        # 从输入 player 引脚反向拖出时，应能匹配 get_unit_owner 的 player 输出
        p2 = find_compatible_pin(NODE_DEFS["get_unit_owner"], source_pin_type="player", source_is_input=True)
        self.assertIsNotNone(p2)
        assert p2 is not None
        self.assertEqual(p2.name, "player")

    def test_all_builtin_templates_compile_and_parse(self) -> None:
        self.assertGreaterEqual(len(BUILTIN_BLUEPRINT_TEMPLATES), 6)
        for key in BUILTIN_BLUEPRINT_TEMPLATES:
            doc = create_blueprint_template(key, f"tpl_{key}", f"模板_{key}")
            res = compile_blueprint(doc)
            self.assertTrue(res.ok, f"模板 {key} 编译失败: {res.errors}")
            self.assertEqual(res.errors, [])
            self.assertEqual(res.unreachable_nodes, [], f"模板 {key} 不应存在孤立节点")
            self.assertGreaterEqual(res.event_count, 1)
            ast.parse(res.code)

    def test_roundtrip_json_and_normalization(self) -> None:
        doc = create_blueprint_template("kill_reward", "my-bad id!", "击杀奖励")
        doc["edges"].append(make_edge_instance("n_evt", "then", "n_evt", "then"))
        doc["edges"].append(make_edge_instance("n_evt", "killer", "n_gold", "delta"))

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "test.bp.json"
            saved = save_blueprint_file(p, doc)
            loaded = load_blueprint_file(p)
            self.assertEqual(saved["id"], "my_bad_id")
            self.assertEqual(loaded["id"], "my_bad_id")
            for e in loaded["edges"]:
                self.assertNotEqual(e["from_node"], e["to_node"])
                self.assertFalse(e["from_node"] == "n_evt" and e["to_pin"] == "delta")

    def test_branch_scope_isolation_and_pure_node_freshness(self) -> None:
        """回归验证：多输出纯节点跨 if/else 分支不产生 UnboundLocalError，且移动单位后重新读取新坐标。"""
        doc = {
            "id": "scope_and_freshness",
            "name": "作用域与纯节点刷新测试",
            "nodes": [
                make_node_instance("event_bus_custom", 0, 0, node_id="ev", values={"event_name": "test:run"}),
                make_node_instance("get_unit_pos", 100, 200, node_id="pos"),
                make_node_instance("flow_branch", 250, 0, node_id="br"),
                make_node_instance("act_log_info", 500, -80, node_id="log_t"),
                make_node_instance("act_move_unit", 500, 100, node_id="mv", values={"x": 999.0, "y": 888.0}),
                make_node_instance("act_log_info", 760, 100, node_id="log_f"),
            ],
            "edges": [
                make_edge_instance("ev", "then", "br", "exec"),
                make_edge_instance("ev", "arg1", "br", "condition"),
                make_edge_instance("ev", "arg0", "pos", "unit"),
                # True 分支读 pos.x
                make_edge_instance("br", "true", "log_t", "exec"),
                make_edge_instance("pos", "x", "log_t", "text"),
                # False 分支先移动单位再读同一个 pos 节点的 x
                make_edge_instance("br", "false", "mv", "exec"),
                make_edge_instance("ev", "arg0", "mv", "unit"),
                make_edge_instance("mv", "then", "log_f", "exec"),
                make_edge_instance("pos", "x", "log_f", "text"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        ast.parse(res.code)

        mock_bus = _MockBus()
        logs: list[str] = []
        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.log_info = lambda s: logs.append(str(s))  # type: ignore[attr-defined]

        old_core = sys.modules.get("core")
        sys.modules["core"] = fake_core
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:scope>", "exec"), ns)
            u = _MockUnit(_MockPlayer(0), "hfoo", x=10.0, y=20.0)
            mock_bus.emit("test:run", u, True)
            mock_bus.emit("test:run", u, False)
            self.assertEqual(logs[0], "10.0")
            self.assertEqual(logs[1], "999.0")
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

    def test_execute_compiled_aoe_frost_nova_against_mocks(self) -> None:
        doc = create_blueprint_template("aoe_frost_nova", "frost_nova_run", "寒冰新星测试")
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)

        mock_bus = _MockBus()
        shakes: list[tuple] = []
        effects: list[tuple] = []
        damages: list[tuple] = []
        buffs: list[tuple] = []
        knockbacks: list[tuple] = []

        caster = _MockUnit(_MockPlayer(0), "Harch", x=100.0, y=100.0)
        enemy1 = _MockUnit(_MockPlayer(11), "hfoo", x=300.0, y=100.0)  # 正东 0°
        enemy2 = _MockUnit(_MockPlayer(11), "hfoo", x=100.0, y=300.0)  # 正北 90°

        class _FakeCamera:
            def shake(self, intensity, duration_ms):
                shakes.append((intensity, duration_ms))

        class _FakeEffect:
            @classmethod
            def play_once(cls, model, x, y, duration_ms=0, scale=1.0):
                effects.append((model, x, y, duration_ms, scale))

        class _FakeTerrain:
            def knockback_unit(self, unit, angle_rad, dist, dur):
                knockbacks.append((unit, round(math.degrees(angle_rad)), dist, dur))

        class _FakeBuffSpec:
            def __init__(self, **kw):
                self.kw = kw

        class _FakeBuffMgr:
            def __init__(self, u):
                self.u = u

            def add(self, spec):
                buffs.append((self.u, spec.kw["buff_id"], spec.kw["duration_ms"]))

        class _FakeDamageKind:
            PHYSICAL = "PHYSICAL"
            MAGICAL = "MAGICAL"
            PURE = "PURE"

        def _fake_deal_damage(src, tgt, amt, kind=None, can_crit=True):
            damages.append((src, tgt, amt, kind))
            return types.SimpleNamespace(final_damage=amt, killed=False)

        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.camera = _FakeCamera()  # type: ignore[attr-defined]
        fake_core.Effect = _FakeEffect  # type: ignore[attr-defined]
        fake_core.terrain = _FakeTerrain()  # type: ignore[attr-defined]

        fake_combat = types.ModuleType("combat")
        fake_c02 = types.ModuleType("combat.c02_buff")
        fake_c02.BuffSpec = _FakeBuffSpec  # type: ignore[attr-defined]
        fake_c02.get_buffs = lambda u: _FakeBuffMgr(u)  # type: ignore[attr-defined]
        fake_c03 = types.ModuleType("combat.c03_damage")
        fake_c03.DamageKind = _FakeDamageKind  # type: ignore[attr-defined]
        fake_c03.deal_damage = _fake_deal_damage  # type: ignore[attr-defined]
        fake_c05 = types.ModuleType("combat.c05_group")
        fake_c05.units_in_circle = lambda x, y, r, **kw: [enemy1, enemy2]  # type: ignore[attr-defined]

        saved_mods = {
            k: sys.modules.get(k)
            for k in ("core", "combat", "combat.c02_buff", "combat.c03_damage", "combat.c05_group")
        }
        sys.modules["core"] = fake_core
        sys.modules["combat"] = fake_combat
        sys.modules["combat.c02_buff"] = fake_c02
        sys.modules["combat.c03_damage"] = fake_c03
        sys.modules["combat.c05_group"] = fake_c05
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:aoe_frost_nova>", "exec"), ns)
            mock_bus.emit("skill:frost_nova", caster)

            self.assertEqual(len(shakes), 1)
            self.assertEqual(effects[0][1:3], (100.0, 100.0))
            self.assertEqual(len(damages), 2)
            self.assertEqual(damages[0][2], 220.0)
            self.assertEqual(damages[0][3], "MAGICAL")
            self.assertEqual(len(buffs), 2)
            self.assertEqual(buffs[0][1], "frost_slow")
            self.assertEqual(knockbacks[0][1], 0)
            self.assertEqual(knockbacks[1][1], 90)
        finally:
            for k, old in saved_mods.items():
                if old is not None:
                    sys.modules[k] = old
                else:
                    sys.modules.pop(k, None)

    def test_execute_compiled_kill_reward_and_wave_spawn(self) -> None:
        doc = create_blueprint_template("kill_reward", "kill_reward_run", "击杀奖励运行测试")
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)

        mock_bus = _MockBus()
        mock_ft = _MockFloatingText()
        _MockPlayer._pool.clear()
        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.floating_text = mock_ft  # type: ignore[attr-defined]

        old_core = sys.modules.get("core")
        sys.modules["core"] = fake_core
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:kill_reward>", "exec"), ns)
            p0 = _MockPlayer.get(0)
            killer = _MockUnit(p0, "Hpal", alive=True)
            victim = _MockUnit(_MockPlayer.get(11), "hfoo", alive=False)

            mock_bus.emit("combat:unit_killed", killer, victim, None)
            self.assertEqual(p0.gold, 50)
            self.assertEqual(mock_ft.records[0][1], "+50g")

            ns["unregister"]()
            mock_bus.emit("combat:unit_killed", killer, victim, None)
            self.assertEqual(p0.gold, 50)
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

        # 波次刷怪模板运行测试
        doc2 = create_blueprint_template("wave_spawn", "wave_spawn_run", "刷怪运行测试")
        res2 = compile_blueprint(doc2)
        self.assertTrue(res2.ok, res2.errors)
        _MockPlayer._pool.clear()
        _MockUnit.created.clear()
        loop_callbacks: list = []

        fake_core2 = types.ModuleType("core")
        fake_core2.loop = lambda interval_ms, cb: (loop_callbacks.append((interval_ms, cb)), types.SimpleNamespace(remove=lambda: None))[1]  # type: ignore[attr-defined]
        fake_core2.Player = _MockPlayer  # type: ignore[attr-defined]
        fake_core2.Unit = _MockUnit  # type: ignore[attr-defined]

        sys.modules["core"] = fake_core2
        try:
            ns2: dict = {}
            exec(compile(res2.code, "<bp:wave_spawn>", "exec"), ns2)
            loop_callbacks[0][1](None)
            self.assertEqual(ns2["_vars"]["wave_no"], 1)
            self.assertEqual(len(_MockUnit.created), 3)
            self.assertIn("第 1 波", _MockPlayer.local().messages[-1][0])
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

    def test_missile_switch_cycle_and_unreachable_diagnostics(self) -> None:
        doc = {
            "id": "complex_flow",
            "name": "复杂流程测试",
            "nodes": [
                make_node_instance("event_bus_custom", 0, 0, node_id="e1", values={"event_name": "cast:fireball"}),
                make_node_instance("flow_switch_str", 220, 0, node_id="sw", values={"case_0": "fire", "case_1": "ice"}),
                make_node_instance("act_launch_missile", 460, -80, node_id="mis", values={"speed": 1000.0}),
                make_node_instance("act_log_info", 760, -80, node_id="hit_log", values={"text": "命中！"}),
                make_node_instance("flow_do_once", 460, 120, node_id="once1"),
                make_node_instance("flow_delay", 660, 120, node_id="d1", values={"delay_ms": 1500}),
                make_node_instance("act_custom_python", 860, 120, node_id="py1", values={"code": "    result = 42"}),
                make_node_instance("act_log_info", 1060, 120, node_id="log1"),
                # 孤立未连接节点
                make_node_instance("act_remove_unit", 300, 400, node_id="orphan1"),
            ],
            "edges": [
                make_edge_instance("e1", "then", "sw", "exec"),
                make_edge_instance("e1", "arg1", "sw", "value"),
                make_edge_instance("sw", "out_0", "mis", "exec"),
                make_edge_instance("e1", "arg0", "mis", "source"),
                make_edge_instance("mis", "on_hit", "hit_log", "exec"),
                make_edge_instance("sw", "default", "once1", "exec"),
                make_edge_instance("once1", "then", "d1", "exec"),
                make_edge_instance("d1", "after", "py1", "exec"),
                make_edge_instance("py1", "then", "log1", "exec"),
                make_edge_instance("py1", "result", "log1", "text"),
                make_edge_instance("log1", "then", "once1", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertIn("orphan1", res.unreachable_nodes)
        self.assertTrue(any("闭环" in w for w in res.warnings))
        self.assertTrue(any("孤立节点" in w for w in res.warnings))
        ast.parse(res.code)

    def test_compile_write_and_trigger_init_wiring(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "src" / "trigger").mkdir(parents=True)
            (proj / "src" / "trigger" / "__init__.py").write_text("import core\n", encoding="utf-8")

            self.assertFalse(is_trigger_init_wired(proj))
            added, init_path = ensure_trigger_init_imports_blueprints(proj)
            self.assertTrue(added)
            self.assertTrue(is_trigger_init_wired(proj))
            # 幂等性验证
            added2, _ = ensure_trigger_init_imports_blueprints(proj)
            self.assertFalse(added2)
            self.assertIn("from . import blueprints", init_path.read_text(encoding="utf-8"))

            doc = create_blueprint_template("chat_gold", "cheat_gold", "测试金币")
            res, out_path = compile_and_write_blueprint(doc, proj)
            self.assertTrue(res.ok)
            assert out_path is not None
            self.assertTrue(out_path.is_file())
            bp_init = proj / "src" / "trigger" / "blueprints" / "__init__.py"
            self.assertIn("from . import cheat_gold", bp_init.read_text(encoding="utf-8"))

            # 批量编译验证
            from war3py_studio.blueprint import compile_all_blueprints

            bp_dir = proj / "src" / "blueprints"
            save_blueprint_file(bp_dir / "cheat_gold.bp.json", doc)
            save_blueprint_file(
                bp_dir / "nova.bp.json",
                create_blueprint_template("aoe_frost_nova", "nova", "新星"),
            )
            ok_cnt, failed = compile_all_blueprints(proj)
            self.assertEqual(ok_cnt, 2)
            self.assertEqual(failed, [])
            self.assertTrue((proj / "src" / "trigger" / "blueprints" / "nova.py").is_file())
            self.assertIn("from . import nova", bp_init.read_text(encoding="utf-8"))

    def test_ue5_custom_event_reroute_flipflop_gate_cooldown_and_math(self) -> None:
        """验证 UE5 自定义蓝图事件、中继透传、FlipFlop、Gate 多入口、Cooldown 与 Select/Clamp/Lerp。"""
        doc = {
            "id": "ue5_nodes_test",
            "name": "UE5 核心节点测试",
            "variables": [{"name": "hits", "type": "int", "default": 0}],
            "nodes": [
                # 自定义事件
                make_node_instance("event_custom_bp", 0, 300, node_id="ce", values={"event_name": "ApplyBonus"}),
                make_node_instance("reroute_exec", 220, 300, node_id="rr_e"),
                make_node_instance("reroute_data", 220, 360, node_id="rr_d"),
                make_node_instance("math_clamp", 320, 380, node_id="clp", values={"min_val": 10.0, "max_val": 50.0}),
                make_node_instance("math_lerp", 500, 380, node_id="lrp", values={"a": 0.0, "b": 100.0, "alpha": 0.25}),
                make_node_instance("math_select", 680, 380, node_id="sel"),
                make_node_instance("act_log_info", 900, 300, node_id="ce_log"),
                # FlipFlop + Gate + Cooldown 入口
                make_node_instance("event_bus_custom", 0, 0, node_id="ev", values={"event_name": "test:ue5"}),
                make_node_instance("flow_flipflop", 240, 0, node_id="ff"),
                make_node_instance("act_call_custom_event", 520, -60, node_id="call_a", values={"event_name": "ApplyBonus", "param_0": 999.0}),
                make_node_instance("flow_gate", 520, 120, node_id="gate", values={"start_closed": True}),
                make_node_instance("act_log_info", 820, 120, node_id="gate_log", values={"text": "GATE_OPENED"}),
                make_node_instance("event_bus_custom", 0, 170, node_id="ev_open", values={"event_name": "test:open_gate"}),
                make_node_instance("event_bus_custom", 0, 520, node_id="ev_cd", values={"event_name": "test:cd"}),
                make_node_instance("flow_cooldown", 260, 520, node_id="cd", values={"cooldown_ms": 1000}),
                make_node_instance("act_log_info", 540, 500, node_id="cd_ok", values={"text": "CD_READY"}),
                make_node_instance("act_log_info", 540, 580, node_id="cd_no", values={"text": "CD_WAIT"}),
            ],
            "edges": [
                # Custom Event 经过 exec+data 中继点 -> Clamp(999->50) / Lerp(25) -> Select(True->50) -> Log
                make_edge_instance("ce", "then", "rr_e", "in"),
                make_edge_instance("rr_e", "out", "ce_log", "exec"),
                make_edge_instance("ce", "param_0", "rr_d", "in"),
                make_edge_instance("rr_d", "out", "clp", "value"),
                make_edge_instance("clp", "result", "sel", "a"),
                make_edge_instance("lrp", "result", "sel", "b"),
                make_edge_instance("ce", "param_1", "sel", "condition"),
                make_edge_instance("sel", "result", "ce_log", "text"),
                # FlipFlop A -> Call Custom Event, B -> Gate Enter
                make_edge_instance("ev", "then", "ff", "exec"),
                make_edge_instance("ff", "a", "call_a", "exec"),
                make_edge_instance("ff", "is_a", "call_a", "param_1"),
                make_edge_instance("ff", "b", "gate", "enter"),
                make_edge_instance("gate", "exit", "gate_log", "exec"),
                make_edge_instance("ev_open", "then", "gate", "open"),
                # Cooldown 测试
                make_edge_instance("ev_cd", "then", "cd", "exec"),
                make_edge_instance("cd", "ready", "cd_ok", "exec"),
                make_edge_instance("cd", "on_cooldown", "cd_no", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertEqual(res.warnings, [])
        ast.parse(res.code)

        mock_bus = _MockBus()
        logs: list[str] = []
        now_ms = [5000]
        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.log_info = lambda s: logs.append(str(s))  # type: ignore[attr-defined]
        fake_core.clock = lambda: now_ms[0]  # type: ignore[attr-defined]

        old_core = sys.modules.get("core")
        sys.modules["core"] = fake_core
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:ue5>", "exec"), ns)
            # 第 1 次触发 -> FlipFlop 走 A -> Call ApplyBonus(999, True) -> Clamp 得 50.0
            mock_bus.emit("test:ue5")
            self.assertEqual(logs[-1], "50.0")
            # 第 2 次触发 -> FlipFlop 走 B -> Gate 初始关闭不输出
            mock_bus.emit("test:ue5")
            self.assertEqual(len(logs), 1)
            # 打开 Gate 后再走 A -> B -> 放行输出 GATE_OPENED
            mock_bus.emit("test:open_gate")
            mock_bus.emit("test:ue5")  # A
            mock_bus.emit("test:ue5")  # B -> Gate open!
            self.assertEqual(logs[-1], "GATE_OPENED")
            # Cooldown：第 1 次就绪，同毫秒第 2 次进冷却，前进 1200ms 后再次就绪
            mock_bus.emit("test:cd")
            self.assertEqual(logs[-1], "CD_READY")
            mock_bus.emit("test:cd")
            self.assertEqual(logs[-1], "CD_WAIT")
            now_ms[0] += 1200
            mock_bus.emit("test:cd")
            self.assertEqual(logs[-1], "CD_READY")
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

    def test_ue5_simulator_runs_all_builtin_templates_with_trace(self) -> None:
        for key in BUILTIN_BLUEPRINT_TEMPLATES:
            doc = create_blueprint_template(key, f"sim_{key}", f"模拟_{key}")
            sim = simulate_blueprint(doc)
            self.assertTrue(sim.ok, f"模板 {key} 模拟运行失败:\n{sim.error}")
            self.assertGreater(len(sim.executed_nodes), 0, f"模板 {key} 应至少高亮 1 个执行节点")
            self.assertGreater(len(sim.executed_edges), 0, f"模板 {key} 应至少高亮 1 条执行连线")
            self.assertGreater(len(sim.logs), 0)

    def test_war3_native_and_japi_full_catalog_compile_and_simulate(self) -> None:
        """验证全部魔兽原生 common.j + JAPI 函数自动索引为蓝图节点，并支持编译与模拟运行。"""
        defs, _metas = ensure_war3_api_loaded(force=True)
        self.assertGreater(len(defs), 2500)
        self.assertIn("war3_cj_CreateUnit", defs)
        self.assertIn("war3_cj_SetUnitScale", defs)
        self.assertIn("war3_cj_GetUnitX", defs)
        self.assertIn("war3_japi_MHAbility_Hide", defs)
        self.assertTrue(defs["war3_cj_GetUnitX"].pure)
        self.assertFalse(defs["war3_cj_SetUnitScale"].pure)

        doc = {
            "id": "war3_native_chain",
            "name": "魔兽原生与JAPI节点测试",
            "nodes": [
                make_node_instance("event_game_start", 0, 0, node_id="ev"),
                make_node_instance("get_player_by_id", 0, 140, node_id="p0", values={"player_id": 0}),
                make_node_instance(
                    "war3_cj_CreateUnit",
                    240,
                    0,
                    node_id="cu",
                    values={"unitid": "hfoo", "x": 120.0, "y": 240.0, "face": 270.0},
                ),
                make_node_instance(
                    "war3_cj_SetUnitScale",
                    520,
                    0,
                    node_id="sc",
                    values={"scaleX": 1.5, "scaleY": 1.5, "scaleZ": 1.5},
                ),
                make_node_instance(
                    "war3_japi_MHAbility_Hide",
                    800,
                    0,
                    node_id="mh",
                    values={"aid": "A001", "flag": True},
                ),
                make_node_instance("war3_cj_GetUnitX", 520, 220, node_id="gx"),
                make_node_instance("act_log_info", 1080, 0, node_id="lg"),
            ],
            "edges": [
                make_edge_instance("ev", "then", "cu", "exec"),
                make_edge_instance("p0", "player", "cu", "id"),
                make_edge_instance("cu", "then", "sc", "exec"),
                make_edge_instance("cu", "result", "sc", "whichUnit"),
                make_edge_instance("sc", "then", "mh", "exec"),
                make_edge_instance("cu", "result", "mh", "u"),
                make_edge_instance("mh", "then", "lg", "exec"),
                make_edge_instance("cu", "result", "gx", "whichUnit"),
                make_edge_instance("gx", "result", "lg", "text"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertIn("cj.CreateUnit(", res.code)
        self.assertIn("ID2I('hfoo')", res.code)
        self.assertIn("Unit.from_ref(", res.code)
        self.assertIn("cj.SetUnitScale(", res.code)
        self.assertIn("japi.MHAbility_Hide(", res.code)
        self.assertIn("cj.GetUnitX(", res.code)
        ast.parse(res.code)

        sres = simulate_blueprint(doc)
        self.assertTrue(sres.ok, sres.error)
        self.assertIn("cu", sres.executed_nodes)
        self.assertIn("sc", sres.executed_nodes)
        self.assertIn("mh", sres.executed_nodes)
        self.assertTrue(any("cj.SetUnitScale" in ln for ln in sres.logs))
        self.assertTrue(any("japi.MHAbility_Hide" in ln for ln in sres.logs))

    def test_custom_nodes_crud_python_import_compile_and_portability(self) -> None:
        """验证自定义节点创建、Python 函数导入、持久化、编译运行与 .bp.json 嵌入式可移植性。"""
        clear_custom_nodes()
        try:
            py_fn_src = (
                "def calc_reward(base: int = 100, mult: float = 1.5) -> int:\n"
                "    '''计算双倍赏金'''\n"
                "    return int(base * mult)\n"
            )
            imp_spec = import_python_function_as_custom_node(py_fn_src)
            self.assertIsNotNone(imp_spec)
            assert imp_spec is not None
            self.assertEqual(imp_spec["node_type"], "custom_calc_reward")
            self.assertEqual([p["name"] for p in imp_spec["inputs"]], ["base", "mult"])
            self.assertEqual([p["name"] for p in imp_spec["outputs"]], ["result"])

            register_custom_node(imp_spec)
            register_custom_node({
                "node_type": "custom_double_val",
                "title": "数值翻倍(纯)",
                "pure": True,
                "color": "#10B981",
                "inputs": [{"name": "x", "label": "输入", "pin_type": "int", "default": 10}],
                "outputs": [{"name": "y", "label": "两倍", "pin_type": "int"}],
                "code": "x * 2",
            })

            with tempfile.TemporaryDirectory() as td:
                proj = Path(td)
                (proj / "src").mkdir()
                save_custom_nodes_for_project(proj)
                clear_custom_nodes()
                reloaded = load_custom_nodes_for_project(proj)
                self.assertEqual(len(reloaded), 2)

                doc = {
                    "id": "custom_bp_test",
                    "name": "自定义节点联调",
                    "nodes": [
                        make_node_instance("event_game_start", 0, 0, node_id="ev"),
                        make_node_instance("custom_double_val", 120, 180, node_id="dbl", values={"x": 40}),
                        make_node_instance("custom_calc_reward", 320, 0, node_id="rew", values={"mult": 2.0}),
                        make_node_instance("act_log_info", 620, 0, node_id="lg"),
                    ],
                    "edges": [
                        make_edge_instance("ev", "then", "rew", "exec"),
                        make_edge_instance("dbl", "y", "rew", "base"),
                        make_edge_instance("rew", "then", "lg", "exec"),
                        make_edge_instance("rew", "result", "lg", "text"),
                    ],
                }
                bp_path = proj / "src" / "blueprints" / "custom_bp_test.bp.json"
                save_blueprint_file(bp_path, doc)

                clear_custom_nodes()
                loaded_doc = load_blueprint_file(bp_path)
                self.assertIn("custom_calc_reward", loaded_doc.get("custom_node_defs", {}))
                sres = simulate_blueprint(loaded_doc)
                self.assertTrue(sres.ok, sres.error)
                self.assertTrue(any("160" in ln for ln in sres.logs), sres.logs)
        finally:
            clear_custom_nodes()

    def test_compiler_v2_cfg_diamond_join_no_exponential_duplication(self) -> None:
        """验证 Compiler v2 CFG 后支配归约：3 层连续菱形分支汇聚，最终公共节点只生成 1 次而非 2^3=8 次。"""
        doc = {
            "id": "cfg_diamond_3",
            "name": "3层菱形汇聚归约测试",
            "nodes": [
                make_node_instance("event_bus_custom", 0, 0, node_id="ev", values={"event_name": "test:diamond"}),
                make_node_instance("flow_branch", 200, 0, node_id="b1"),
                make_node_instance("act_log_info", 420, -80, node_id="t1", values={"text": "T1"}),
                make_node_instance("act_log_info", 420, 80, node_id="f1", values={"text": "F1"}),
                make_node_instance("flow_branch", 660, 0, node_id="b2"),
                make_node_instance("act_log_info", 880, -80, node_id="t2", values={"text": "T2"}),
                make_node_instance("act_log_info", 880, 80, node_id="f2", values={"text": "F2"}),
                make_node_instance("flow_branch", 1120, 0, node_id="b3"),
                make_node_instance("act_log_info", 1340, -80, node_id="t3", values={"text": "T3"}),
                make_node_instance("act_log_info", 1340, 80, node_id="f3", values={"text": "F3"}),
                make_node_instance("act_log_info", 1600, 0, node_id="final", values={"text": "FINAL_JOIN_ONCE"}),
            ],
            "edges": [
                make_edge_instance("ev", "then", "b1", "exec"),
                make_edge_instance("ev", "arg0", "b1", "condition"),
                make_edge_instance("b1", "true", "t1", "exec"),
                make_edge_instance("b1", "false", "f1", "exec"),
                make_edge_instance("t1", "then", "b2", "exec"),
                make_edge_instance("f1", "then", "b2", "exec"),
                make_edge_instance("ev", "arg1", "b2", "condition"),
                make_edge_instance("b2", "true", "t2", "exec"),
                make_edge_instance("b2", "false", "f2", "exec"),
                make_edge_instance("t2", "then", "b3", "exec"),
                make_edge_instance("f2", "then", "b3", "exec"),
                make_edge_instance("ev", "arg0", "b3", "condition"),
                make_edge_instance("b3", "true", "t3", "exec"),
                make_edge_instance("b3", "false", "f3", "exec"),
                make_edge_instance("t3", "then", "final", "exec"),
                make_edge_instance("f3", "then", "final", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        # 核心断言：FINAL_JOIN_ONCE 在整个生成文件中严格只出现 1 次！
        self.assertEqual(res.code.count("FINAL_JOIN_ONCE"), 1, res.code)
        self.assertIn("final", res.node_line_map)
        ast.parse(res.code)

        # 运行时验证路径准确
        mock_bus = _MockBus()
        logs: list[str] = []
        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.log_info = lambda s: logs.append(str(s))  # type: ignore[attr-defined]
        old_core = sys.modules.get("core")
        sys.modules["core"] = fake_core
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:diamond>", "exec"), ns)
            mock_bus.emit("test:diamond", True, False)
            self.assertEqual(logs, ["T1", "F2", "T3", "FINAL_JOIN_ONCE"])
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

    def test_compiler_v2_custom_hoisting_no_shadowing_and_rand_fanout_and_hot_reload(self) -> None:
        """验证自定义节点函数提升不覆盖事件变量、随机数扇出单次求值、联机防异步告警与热重载防重复订阅。"""
        clear_custom_nodes()
        try:
            register_custom_node({
                "node_type": "custom_shadow_unit",
                "title": "隔离变量测试",
                "pure": False,
                "inputs": [{"name": "unit", "label": "单位", "pin_type": "unit"}],
                "outputs": [{"name": "tag", "label": "标签", "pin_type": "str"}],
                "code": "tag = getattr(unit, 'type_code', 'none')\nunit = 'CLOBBERED_IF_INLINE'",
            })
            doc = {
                "id": "hot_reload_and_hoist",
                "name": "函数提升与热重载测试",
                "nodes": [
                    make_node_instance("event_unit_create", 0, 0, node_id="ev"),
                    make_node_instance("custom_shadow_unit", 240, 0, node_id="cn1"),
                    make_node_instance("custom_shadow_unit", 480, 0, node_id="cn2"),
                    make_node_instance("math_random_int", 480, 220, node_id="rnd", values={"lo": 1, "hi": 999999}),
                    make_node_instance("str_format", 740, 220, node_id="fmt", values={"template": "{a}=={b}"}),
                    make_node_instance("act_log_info", 740, 0, node_id="lg1"),
                    make_node_instance("act_log_info", 1000, 0, node_id="lg2"),
                ],
                "edges": [
                    make_edge_instance("ev", "then", "cn1", "exec"),
                    make_edge_instance("ev", "unit", "cn1", "unit"),
                    make_edge_instance("cn1", "then", "cn2", "exec"),
                    make_edge_instance("ev", "unit", "cn2", "unit"),
                    make_edge_instance("cn2", "then", "lg1", "exec"),
                    make_edge_instance("cn2", "tag", "lg1", "text"),
                    make_edge_instance("lg1", "then", "lg2", "exec"),
                    make_edge_instance("rnd", "value", "fmt", "a"),
                    make_edge_instance("rnd", "value", "fmt", "b"),
                    make_edge_instance("fmt", "text", "lg2", "text"),
                ],
            }
            res = compile_blueprint(doc)
            self.assertTrue(res.ok, res.errors)
            # 同一自定义节点放了 2 次，模块级辅助函数只生成 1 份！
            self.assertEqual(res.code.count("def _cn_custom_shadow_unit("), 1)
            ast.parse(res.code)

            mock_bus = _MockBus()
            logs: list[str] = []
            seq_rand = iter([77777, 88888, 99999])
            fake_core = types.ModuleType("core")
            fake_core.Events = types.SimpleNamespace(UNIT_CREATE="unit:create")  # type: ignore[attr-defined]
            fake_core.bus = mock_bus  # type: ignore[attr-defined]
            fake_core.log_info = lambda s: logs.append(str(s))  # type: ignore[attr-defined]
            fake_core.rand_int = lambda lo, hi: next(seq_rand)  # type: ignore[attr-defined]

            old_core = sys.modules.get("core")
            sys.modules["core"] = fake_core
            try:
                # 模拟热重载：连续 exec 两次同 ID 蓝图，旧订阅应自动被清理，绝不重复触发！
                ns1: dict = {}
                exec(compile(res.code, "<bp:v1>", "exec"), ns1)
                ns2: dict = {}
                exec(compile(res.code, "<bp:v2>", "exec"), ns2)

                u = _MockUnit(_MockPlayer(0), "Hpal")
                mock_bus.emit("unit:create", u)
                # 只触发 1 次（2 条 log），且 cn2 读到的依然是 'Hpal' 而非 'CLOBBERED'，且随机数两边一致！
                self.assertEqual(logs, ["Hpal", "77777==77777"])
                ns2["unregister"]()
            finally:
                if old_core is not None:
                    sys.modules["core"] = old_core
                else:
                    sys.modules.pop("core", None)
        finally:
            clear_custom_nodes()

    def test_compiler_v2_desync_linter_and_required_pin_warnings(self) -> None:
        """验证魔兽联机 GetLocalPlayer 异步静态检测与必填引脚缺失警告。"""
        ensure_war3_api_loaded()
        doc = {
            "id": "desync_lint_test",
            "name": "防异步检查",
            "nodes": [
                make_node_instance("event_game_start", 0, 0, node_id="ev"),
                make_node_instance("war3_cj_GetLocalPlayer", 0, 180, node_id="lp"),
                make_node_instance("get_player_by_id", 0, 280, node_id="p0", values={"player_id": 0}),
                make_node_instance("logic_compare", 220, 200, node_id="cmp", values={"op": "=="}),
                make_node_instance("flow_branch", 440, 0, node_id="br"),
                make_node_instance("act_create_unit", 700, 0, node_id="cu", values={"unit_id": "hfoo"}),
                make_node_instance("act_deal_damage", 980, 0, node_id="dmg"),
            ],
            "edges": [
                make_edge_instance("ev", "then", "br", "exec"),
                make_edge_instance("lp", "result", "cmp", "a"),
                make_edge_instance("p0", "player", "cmp", "b"),
                make_edge_instance("cmp", "result", "br", "condition"),
                make_edge_instance("br", "true", "cu", "exec"),
                make_edge_instance("cu", "then", "dmg", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertTrue(any("联机异步风险" in w for w in res.warnings), res.warnings)
        self.assertTrue(any("必填引脚" in w for w in res.warnings), res.warnings)
        self.assertTrue(any(d.level == "desync" and d.node_id == "cu" for d in res.diagnostics))
        self.assertTrue(any(d.node_id == "dmg" for d in res.diagnostics))

    def test_compiler_v2_irreducible_multi_entry_join_hoisting(self) -> None:
        """验证不可规约多入口汇聚（Switch 中 2 分支汇入共享尾链、第 3 分支独立退出）自动提取为 _join 函数。"""
        doc = {
            "id": "irreducible_join",
            "name": "不可规约汇聚提取测试",
            "nodes": [
                make_node_instance("event_bus_custom", 0, 0, node_id="ev", values={"event_name": "test:sw"}),
                make_node_instance("flow_switch_str", 200, 0, node_id="sw", values={"case_0": "a", "case_1": "b", "case_2": "c"}),
                make_node_instance("act_log_info", 460, -100, node_id="pa", values={"text": "PRE_A"}),
                make_node_instance("act_log_info", 460, 20, node_id="pb", values={"text": "PRE_B"}),
                make_node_instance("act_log_info", 460, 160, node_id="pc", values={"text": "ONLY_C"}),
                make_node_instance("act_log_info", 740, -40, node_id="shared_tail", values={"text": "SHARED_TAIL_ONCE"}),
                make_node_instance("act_log_info", 1000, -40, node_id="shared_end", values={"text": "SHARED_END_ONCE"}),
            ],
            "edges": [
                make_edge_instance("ev", "then", "sw", "exec"),
                make_edge_instance("ev", "arg0", "sw", "value"),
                make_edge_instance("sw", "out_0", "pa", "exec"),
                make_edge_instance("sw", "out_1", "pb", "exec"),
                make_edge_instance("sw", "out_2", "pc", "exec"),
                make_edge_instance("pa", "then", "shared_tail", "exec"),
                make_edge_instance("pb", "then", "shared_tail", "exec"),
                make_edge_instance("shared_tail", "then", "shared_end", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertIn("def _join_shared_tail():", res.code)
        self.assertEqual(res.code.count("SHARED_TAIL_ONCE"), 1)
        self.assertEqual(res.code.count("SHARED_END_ONCE"), 1)
        ast.parse(res.code)

        mock_bus = _MockBus()
        logs: list[str] = []
        fake_core = types.ModuleType("core")
        fake_core.bus = mock_bus  # type: ignore[attr-defined]
        fake_core.log_info = lambda s: logs.append(str(s))  # type: ignore[attr-defined]
        old_core = sys.modules.get("core")
        sys.modules["core"] = fake_core
        try:
            ns: dict = {}
            exec(compile(res.code, "<bp:irred>", "exec"), ns)
            mock_bus.emit("test:sw", "a")
            mock_bus.emit("test:sw", "b")
            mock_bus.emit("test:sw", "c")
            self.assertEqual(
                logs,
                ["PRE_A", "SHARED_TAIL_ONCE", "SHARED_END_ONCE", "PRE_B", "SHARED_TAIL_ONCE", "SHARED_END_ONCE", "ONLY_C"],
            )
            ns["unregister"]()
        finally:
            if old_core is not None:
                sys.modules["core"] = old_core
            else:
                sys.modules.pop("core", None)

    def test_simulator_time_travel_steps_and_breakpoint_hit(self) -> None:
        """验证模拟器时间旅行步骤列表与 F9 断点命中定位。"""
        doc = create_blueprint_template("kill_reward", "bp_step_test", "单步断点测试")
        sres = simulate_blueprint(doc, breakpoints={"n_gold"})
        self.assertTrue(sres.ok, sres.error)
        self.assertGreaterEqual(len(sres.steps), 4)
        self.assertIsNotNone(sres.first_breakpoint_step)
        assert sres.first_breakpoint_step is not None
        self.assertEqual(sres.steps[sres.first_breakpoint_step].node_id, "n_gold")

    def test_war3_full_libraries_bj_ai_enums_compile_and_simulate(self) -> None:
        """验证全量 3800+ 魔兽原生(common.j)/BJ(blizzard.j)/JAPI/AI 函数、YDWE 中文名、枚举下拉与编译模拟。"""
        from war3py_studio.blueprint.catalog import (
            get_war3_api_counts,
            get_war3_enum_choices,
            match_node_keywords,
        )

        defs, metas = ensure_war3_api_loaded()
        counts = get_war3_api_counts()
        self.assertGreaterEqual(counts["war3_common"], 1150)
        self.assertGreaterEqual(counts["war3_bj"], 900)
        self.assertGreaterEqual(counts["war3_japi"], 1500)
        self.assertGreaterEqual(counts["war3_ai"], 120)
        self.assertGreaterEqual(counts["enums"], 400)

        # 验证 YDWE 中文名注入与自动枚举引脚绑定
        nd_dmg = defs["war3_cj_UnitDamageTarget"]
        p_atk = next(p for p in nd_dmg.inputs if p.name == "attackType")
        self.assertEqual(p_atk.picker, "war3_enum:attacktype")
        self.assertTrue(any("ATTACK_TYPE_HERO" in c for c in p_atk.choices))

        nd_bj = defs["war3_bj_BJDebugMsg"]
        self.assertIn("Debug", nd_bj.title)
        self.assertGreaterEqual(len(get_war3_enum_choices("unitstate")), 4)
        self.assertGreaterEqual(
            sum(1 for k, nd in defs.items() if match_node_keywords(nd, "伤害 单位", metas[k]) >= 0),
            10,
        )

        # 端到端编译 + 模拟：混用 common.j 枚举参数 + war3_const + blizzard.j BJ + common.ai
        doc = {
            "id": "war3_full_libs_test",
            "name": "魔兽全量库联调",
            "nodes": [
                make_node_instance("event_unit_create", 0, 0, node_id="ev"),
                make_node_instance(
                    "war3_cj_UnitDamageTarget",
                    240,
                    0,
                    node_id="cj_dmg",
                    values={
                        "amount": 99.0,
                        "attack": True,
                        "ranged": False,
                        "attackType": "ATTACK_TYPE_HERO · 攻击类型 英雄",
                        "damageType": "DAMAGE_TYPE_MAGIC",
                        "weaponType": "WEAPON_TYPE_WHOKNOWS",
                    },
                ),
                make_node_instance("war3_const", 240, 260, node_id="wc", values={"const_name": "UNIT_STATE_LIFE · 生命值"}),
                make_node_instance("war3_cj_GetUnitState", 480, 220, node_id="gus"),
                make_node_instance("war3_bj_BJDebugMsg", 560, 0, node_id="bj_msg", values={"msg": "BJ_OK"}),
                make_node_instance("war3_ai_AttackMoveXY", 840, 0, node_id="ai_atk", values={"x": 100, "y": 200}),
            ],
            "edges": [
                make_edge_instance("ev", "then", "cj_dmg", "exec"),
                make_edge_instance("ev", "unit", "cj_dmg", "whichUnit"),
                make_edge_instance("ev", "unit", "cj_dmg", "target"),
                make_edge_instance("cj_dmg", "then", "bj_msg", "exec"),
                make_edge_instance("ev", "unit", "gus", "whichUnit"),
                make_edge_instance("wc", "value", "gus", "whichUnitState"),
                make_edge_instance("gus", "result", "bj_msg", "msg"),
                make_edge_instance("bj_msg", "then", "ai_atk", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        self.assertIn("from jass import code as bj", res.code)
        self.assertIn("from jass import ai as jass_ai", res.code)
        self.assertIn("from jass import variables as jvars", res.code)
        self.assertIn("jvars.ATTACK_TYPE_HERO", res.code)
        self.assertIn("jvars.DAMAGE_TYPE_MAGIC", res.code)
        self.assertIn("jvars.UNIT_STATE_LIFE", res.code)
        self.assertIn("bj.BJDebugMsg(", res.code)
        self.assertIn("jass_ai.AttackMoveXY(", res.code)
        ast.parse(res.code)

        sres = simulate_blueprint(doc)
        self.assertTrue(sres.ok, sres.error)
        self.assertIn("bj_msg", sres.executed_nodes)
        self.assertIn("ai_atk", sres.executed_nodes)
        self.assertTrue(any("[BJ]" in ln for ln in sres.logs), sres.logs)
        self.assertTrue(any("[AI]" in ln for ln in sres.logs), sres.logs)

    def test_minigame_discovered_compiler_fixes_widget_unwrap_and_open_switch_join(self) -> None:
        """回归验证小游戏实战发现的 4 项编译器修复：widget 句柄拆包、未连 default 的 Switch 不误外提汇聚点、DEBUFF 极性、字面量 emit 参数。"""
        ensure_war3_api_loaded()
        doc = {
            "id": "minigame_fixes_reg",
            "name": "小游戏回归校验",
            "nodes": [
                make_node_instance("event_unit_create", 0, 0, node_id="ev"),
                make_node_instance("war3_cj_UnitDamageTarget", 220, 0, node_id="udt", values={"amount": 10.0}),
                make_node_instance("act_apply_buff", 460, 0, node_id="ab", values={"buff_id": "b1", "polarity": "DEBUFF"}),
                make_node_instance("act_emit_event", 700, 0, node_id="em", values={"event_name": "arena:go", "arg0": 1, "arg1": "ok"}),
                make_node_instance("flow_switch_str", 940, 0, node_id="sw", values={"value": "99", "case_0": "3", "case_1": "5"}),
                make_node_instance("act_log_info", 1200, -40, node_id="c0", values={"text": "C0"}),
                make_node_instance("act_log_info", 1200, 60, node_id="c1", values={"text": "C1"}),
                make_node_instance("act_log_info", 1460, 0, node_id="tail", values={"text": "ONLY_3_OR_5"}),
            ],
            "edges": [
                make_edge_instance("ev", "then", "udt", "exec"),
                make_edge_instance("ev", "unit", "udt", "whichUnit"),
                make_edge_instance("ev", "unit", "udt", "target"),
                make_edge_instance("udt", "then", "ab", "exec"),
                make_edge_instance("ev", "unit", "ab", "unit"),
                make_edge_instance("ab", "then", "em", "exec"),
                make_edge_instance("em", "then", "sw", "exec"),
                make_edge_instance("sw", "out_0", "c0", "exec"),
                make_edge_instance("sw", "out_1", "c1", "exec"),
                make_edge_instance("c0", "then", "tail", "exec"),
                make_edge_instance("c1", "then", "tail", "exec"),
            ],
        }
        res = compile_blueprint(doc)
        self.assertTrue(res.ok, res.errors)
        # 1) widget 参数也必须拆包 game_ref
        self.assertGreaterEqual(res.code.count("getattr(unit, 'game_ref', unit)"), 2, res.code)
        # 2) DEBUFF 规范化为 'negative'
        self.assertIn("polarity='negative'", res.code)
        # 3) 字面量 arg0 / arg1 必须传给 bus.emit
        self.assertIn("bus.emit('arena:go', 1, 'ok')", res.code)
        # 4) 未连 default 的 Switch 在 value='99' 时绝不能误执行 tail
        sres = simulate_blueprint(doc)
        self.assertTrue(sres.ok, sres.error)
        self.assertNotIn("tail", sres.executed_nodes)

    def test_deep_audit_keyword_guard_hoisted_error_pinpoint_desync_and_smart_defaults(self) -> None:
        """深度审计回归测试：关键字标识符转义、自定义/内联语法错误反查节点、原生函数异步检测、未定义事件、智能默认值与属性别名。"""
        import keyword
        from war3py_studio.blueprint.schema import sanitize_identifier

        defs, _ = ensure_war3_api_loaded()

        # 1) Python 保留关键字必须自动转义，避免生成 `from . import import` 或 `def f(from):`
        for kw in ("from", "class", "import", "def", "return", "None", "True", "False", "lambda"):
            safe = sanitize_identifier(kw)
            self.assertTrue(safe.isidentifier() and not keyword.iskeyword(safe), (kw, safe))

        # 2) 魔兽常用函数智能默认值（缩放=1.0 / 染色=255 / 音量=127）
        nd_scale = defs["war3_cj_SetUnitScale"]
        self.assertEqual(next(p for p in nd_scale.inputs if p.name == "scaleX").default, 1.0)
        nd_color = defs["war3_cj_SetUnitVertexColor"]
        self.assertEqual(next(p for p in nd_color.inputs if p.name == "red").default, 255)
        nd_vol = defs["war3_cj_SetSoundVolume"]
        self.assertEqual(next(p for p in nd_vol.inputs if p.name == "volume").default, 127)

        # 3) 英文属性别名自动映射为正式中文 ATTR_SPECS 属性名 + 未定义自定义事件不报语法错
        doc_alias = {
            "id": "import",  # 关键字蓝图 ID 也会被安全转义
            "name": "属性别名与未定义事件",
            "nodes": [
                make_node_instance("event_unit_create", 0, 0, node_id="ev"),
                make_node_instance(
                    "act_apply_buff",
                    240,
                    0,
                    node_id="bf",
                    values={"buff_id": "slow", "attr_name": "move_speed_pct", "attr_val": -30.0},
                ),
                make_node_instance("act_call_custom_event", 520, 0, node_id="ce_miss", values={"event_name": "NoSuchEvt"}),
            ],
            "edges": [
                make_edge_instance("ev", "then", "bf", "exec"),
                make_edge_instance("ev", "unit", "bf", "unit"),
                make_edge_instance("bf", "then", "ce_miss", "exec"),
            ],
        }
        res_alias = compile_blueprint(doc_alias)
        self.assertTrue(res_alias.ok, res_alias.errors)
        self.assertIn("'移速%': -30.0", res_alias.code)
        self.assertIn("pass  # 未找到自定义蓝图事件", res_alias.code)
        self.assertTrue(any(d.node_id == "ce_miss" for d in res_alias.diagnostics))

        # 4) 魔兽原生函数 war3_cj_CreateUnit 在 GetLocalPlayer 分支下必须触发异步告警
        doc_ds = {
            "id": "desync_war3_native",
            "nodes": [
                make_node_instance("event_game_start", 0, 0, node_id="ev"),
                make_node_instance("war3_cj_GetLocalPlayer", 0, 180, node_id="lp"),
                make_node_instance("get_player_by_id", 0, 280, node_id="p0", values={"player_id": 0}),
                make_node_instance("logic_compare", 200, 200, node_id="cmp", values={"op": "=="}),
                make_node_instance("flow_branch", 420, 0, node_id="br"),
                make_node_instance("war3_cj_CreateUnit", 680, 0, node_id="cu_native"),
            ],
            "edges": [
                make_edge_instance("ev", "then", "br", "exec"),
                make_edge_instance("lp", "result", "cmp", "a"),
                make_edge_instance("p0", "player", "cmp", "b"),
                make_edge_instance("cmp", "result", "br", "condition"),
                make_edge_instance("br", "true", "cu_native", "exec"),
            ],
        }
        res_ds = compile_blueprint(doc_ds)
        self.assertTrue(res_ds.ok, res_ds.errors)
        self.assertTrue(any(d.level == "desync" and d.node_id == "cu_native" for d in res_ds.diagnostics))

        # 5) 内联 Python 与模块级提升自定义节点语法错误均精准反查到源 node_id
        doc_bad_py = {
            "id": "bad_inline_py",
            "nodes": [
                make_node_instance("event_game_start", 0, 0, node_id="ev"),
                make_node_instance("act_custom_python", 240, 0, node_id="n_bad_py", values={"code": "result = ((("}),
            ],
            "edges": [make_edge_instance("ev", "then", "n_bad_py", "exec")],
        }
        res_bad_py = compile_blueprint(doc_bad_py)
        self.assertFalse(res_bad_py.ok)
        self.assertTrue(any(d.level == "error" and d.node_id == "n_bad_py" for d in res_bad_py.diagnostics))

        clear_custom_nodes()
        try:
            register_custom_node({
                "node_type": "custom_broken_hoist",
                "title": "语法错误自定义节点",
                "pure": False,
                "inputs": [{"name": "from", "label": "From", "pin_type": "int", "default": 1}],
                "outputs": [{"name": "out", "label": "Out", "pin_type": "int"}],
                "code": "if from_val == 1\n    out = 2",
            })
            doc_bad_cn = {
                "id": "bad_hoisted_cn",
                "nodes": [
                    make_node_instance("event_game_start", 0, 0, node_id="ev"),
                    make_node_instance("custom_broken_hoist", 240, 0, node_id="n_bad_cn"),
                ],
                "edges": [make_edge_instance("ev", "then", "n_bad_cn", "exec")],
            }
            res_bad_cn = compile_blueprint(doc_bad_cn)
            self.assertFalse(res_bad_cn.ok)
            self.assertTrue(any(d.level == "error" and d.node_id == "n_bad_cn" for d in res_bad_cn.diagnostics))
            s_ln, e_ln = res_bad_cn.node_line_map["n_bad_cn"]
            self.assertLessEqual(e_ln - s_ln, 5)
        finally:
            clear_custom_nodes()

    def test_ui_designer_blueprint_linkage_nodes_desync_scanner_and_simulator(self) -> None:
        """验证蓝图与 UI 设计器双向联动：12 个 UI 节点编译与模拟、本地 UI 异步检测、.ui.json 扫描与 .bp.json 事件发现。"""
        from war3py_studio.blueprint import scan_project_ui_layouts
        from war3py_studio.ui_designer.schema import create_default_widget, save_layout_file, scan_project_ui_events

        # 1) 内置 ui_hud_shop 模板编译与模拟通过
        tpl_doc = create_blueprint_template("ui_hud_shop", "bp_ui_tpl", "UI 联动模板")
        res_tpl = compile_blueprint(tpl_doc)
        self.assertTrue(res_tpl.ok, res_tpl.errors)
        self.assertIn("ui_sync.on('ui:claim_bonus'", res_tpl.code)
        self.assertIn("_bp_ui_get('arena_hud'", res_tpl.code)
        sim_tpl = simulate_blueprint(tpl_doc)
        self.assertTrue(sim_tpl.ok, sim_tpl.error)
        self.assertIn("n_upd", sim_tpl.executed_nodes)

        # 2) 全 12 个 UI 节点端到端编译 + 模拟
        doc_all_ui = {
            "id": "all_ui_nodes",
            "name": "全 UI 节点联调",
            "nodes": [
                make_node_instance("event_game_start", 0, 0, node_id="ev_s"),
                make_node_instance("act_ui_hide_native", 220, 0, node_id="hn", values={"keep_minimap": True}),
                make_node_instance("act_ui_open_layout", 460, 0, node_id="op", values={"layout_id": "hud", "visible": True, "init_key": "wave", "init_val": 1}),
                make_node_instance("act_ui_set_data_batch", 720, 0, node_id="sb", values={"layout_id": "hud", "k1": "gold", "v1": 500, "k2": "title", "v2": "开战"}),
                make_node_instance("act_ui_toggle_layout", 980, 0, node_id="tg", values={"layout_id": "shop"}),
                make_node_instance("act_ui_close_layout", 1240, 0, node_id="cl", values={"layout_id": "shop"}),
                make_node_instance("act_ui_screen_flash", 1480, 0, node_id="fl", values={"color": "#FF222288", "duration": 0.4, "mode": "vignette"}),
                make_node_instance("act_ui_emit_sync_click", 1720, 0, node_id="em", values={"sync_key": "shop:buy", "payload": "sword"}),
                make_node_instance("get_ui_layout_visible", 720, 220, node_id="gv", values={"layout_id": "hud"}),
                make_node_instance("get_ui_data_value", 980, 220, node_id="gd", values={"layout_id": "hud", "key": "gold", "default_val": 0}),
                make_node_instance("act_log_info", 1960, 0, node_id="lg"),
                make_node_instance("event_ui_action", 0, 320, node_id="ev_loc", values={"action": "ui:slider_vol"}),
                make_node_instance("act_ui_set_data", 280, 320, node_id="sd_loc", values={"layout_id": "hud", "key": "vol"}),
                make_node_instance("event_ui_sync_click", 0, 520, node_id="ev_syn", values={"sync_key": "shop:buy"}),
                make_node_instance("act_add_gold", 280, 520, node_id="gd_syn", values={"delta": 50}),
            ],
            "edges": [
                make_edge_instance("ev_s", "then", "hn", "exec"),
                make_edge_instance("hn", "then", "op", "exec"),
                make_edge_instance("op", "then", "sb", "exec"),
                make_edge_instance("sb", "then", "tg", "exec"),
                make_edge_instance("tg", "then", "cl", "exec"),
                make_edge_instance("cl", "then", "fl", "exec"),
                make_edge_instance("fl", "then", "em", "exec"),
                make_edge_instance("em", "then", "lg", "exec"),
                make_edge_instance("gd", "value", "lg", "text"),
                make_edge_instance("ev_loc", "then", "sd_loc", "exec"),
                make_edge_instance("ev_loc", "value", "sd_loc", "value"),
                make_edge_instance("ev_syn", "then", "gd_syn", "exec"),
                make_edge_instance("ev_syn", "player", "gd_syn", "player"),
            ],
        }
        res_all = compile_blueprint(doc_all_ui)
        self.assertTrue(res_all.ok, res_all.errors)
        self.assertFalse(any(d.level == "desync" for d in res_all.diagnostics), res_all.diagnostics)
        sim_all = simulate_blueprint(doc_all_ui)
        self.assertTrue(sim_all.ok, sim_all.error)
        self.assertIn("gd_syn", sim_all.executed_nodes)
        self.assertIn("sd_loc", sim_all.executed_nodes)

        # 3) 本地异步 UI 事件中直接扣/加金币必须触发联机异步风险诊断
        doc_async_bad = {
            "id": "ui_async_desync",
            "nodes": [
                make_node_instance("event_ui_action", 0, 0, node_id="ev_loc", values={"action": "ui:cheat"}),
                make_node_instance("get_player_by_id", 0, 160, node_id="p0", values={"player_id": 0}),
                make_node_instance("act_add_gold", 280, 0, node_id="bad_gold", values={"delta": 100}),
            ],
            "edges": [
                make_edge_instance("ev_loc", "then", "bad_gold", "exec"),
                make_edge_instance("p0", "player", "bad_gold", "player"),
            ],
        }
        res_bad = compile_blueprint(doc_async_bad)
        self.assertTrue(res_bad.ok)
        self.assertTrue(any(d.level == "desync" and d.node_id == "bad_gold" for d in res_bad.diagnostics), res_bad.diagnostics)

        # 4) 双向项目扫描：蓝图扫描 .ui.json 布局/动作/数据键 + UI 设计器扫描 .bp.json 事件
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            ui_dir = proj / "src" / "ui_layouts"
            bp_dir = proj / "src" / "blueprints"
            ui_dir.mkdir(parents=True)
            bp_dir.mkdir(parents=True)
            w_pan = create_default_widget("panel", "p1", w=400, h=200)
            w_txt = create_default_widget("text", "t1", parent_id="p1")
            w_txt["props"]["text"] = "波次 {{wave_num}}"
            w_bar = create_default_widget("progress", "b1", parent_id="p1")
            w_bar["bind_key"] = "boss_hp_ratio"
            w_btn = create_default_widget("button", "btn1", parent_id="p1")
            w_btn["action_mode"] = "sync"
            w_btn["action"] = "shop:buy_item"
            save_layout_file(ui_dir / "my_hud.ui.json", {"id": "my_hud", "name": "主HUD", "widgets": [w_pan, w_txt, w_bar, w_btn]})
            save_blueprint_file(bp_dir / "bp_ui.bp.json", tpl_doc)

            cat = scan_project_ui_layouts(proj)
            self.assertIn(("my_hud", "主HUD"), cat.layouts)
            self.assertTrue(any(a[0] == "shop:buy_item" and a[1] == "sync" for a in cat.actions))
            key_names = {k[0] for k in cat.data_keys}
            self.assertIn("wave_num", key_names)
            self.assertIn("boss_hp_ratio", key_names)

            evs = scan_project_ui_events(proj)
            self.assertIn(("ui:claim_bonus", "sync"), evs)

    def test_blueprint_resource_integration_assets_tables_audit_and_release_pipeline(self) -> None:
        """验证蓝图全链路资源接入：魔兽原生资源/7类物编自动绑定、外部资源归档导入、配表/物品节点、缺失资源审计与 runner 发布自动编译隔离。"""
        import json
        from war3py_studio.blueprint import (
            audit_blueprint_resources,
            extract_blueprint_resources,
            import_external_asset_to_project,
            scan_project_assets,
            scan_project_data_tables,
        )
        from war3py_studio.config import StudioConfig
        from war3py_studio.runner import (
            _auto_compile_blueprints,
            _is_blueprints_newer_than_compiled,
            _stage_release_scripts,
        )

        defs, _ = ensure_war3_api_loaded()

        # 1) 全量魔兽原生函数自动绑定模型/音效/贴图与 7 类物编 picker
        self.assertEqual(next(p for p in defs["war3_cj_CreateUnit"].inputs if p.name == "unitid").picker, "unit_id")
        self.assertEqual(next(p for p in defs["war3_cj_UnitAddItemById"].inputs if p.name == "itemId").picker, "item_id")
        self.assertEqual(next(p for p in defs["war3_cj_AddSpecialEffect"].inputs if p.name == "modelName").picker, "model")
        self.assertEqual(next(p for p in defs["war3_cj_PlayMusic"].inputs if p.name == "musicName").picker, "sound")
        self.assertEqual(next(p for p in defs["war3_cj_CreateImage"].inputs if p.name == "file").picker, "image")
        self.assertEqual(next(p for p in defs["war3_cj_CreateDestructable"].inputs if p.name == "objectid").picker, "destructable_id")
        self.assertEqual(next(p for p in defs["war3_cj_SetPlayerTechResearched"].inputs if p.name == "techid").picker, "upgrade_id")

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "proj"
            (proj / "src" / "data").mkdir(parents=True)
            (proj / "src" / "blueprints").mkdir(parents=True)
            (proj / "src" / "trigger").mkdir(parents=True)
            (proj / "src" / "data" / "weapons.json").write_text(
                json.dumps([{"id": "I001", "name": "圣光巨剑", "atk": 99}], ensure_ascii=False),
                encoding="utf-8",
            )

            # 2) 外部模型归档导入到 assets/models/（再次导入项目内文件不重复拷贝）
            ext_mdx = Path(td) / "boss_slash.mdx"
            ext_mdx.write_bytes(b"MDLX_FAKE_DATA")
            rel1 = import_external_asset_to_project(ext_mdx, proj, "model")
            self.assertEqual(rel1, r"models\boss_slash.mdx")
            self.assertTrue((proj / "assets" / "models" / "boss_slash.mdx").is_file())
            rel2 = import_external_asset_to_project(proj / "assets" / "models" / "boss_slash.mdx", proj, "model")
            self.assertEqual(rel2, rel1)

            assets = scan_project_assets(proj, None, "model")
            self.assertTrue(any(a.source == "project" and a.path == r"models\boss_slash.mdx" for a in assets))
            self.assertTrue(any(a.source == "war3" for a in assets))
            self.assertIn("weapons", scan_project_data_tables(proj))

            # 3) 物品节点 + 配表节点 + 存在/缺失资源静态审计
            doc = {
                "id": "res_test_bp",
                "name": "资源接入测试",
                "nodes": [
                    make_node_instance("event_unit_create", 0, 0, node_id="ev"),
                    make_node_instance("act_create_item", 220, 0, node_id="ci", values={"item_id": "afac", "x": 10.0, "y": 20.0}),
                    make_node_instance("act_give_item", 460, 0, node_id="gi", values={"item_id": "afac"}),
                    make_node_instance("act_play_effect", 700, 0, node_id="fx_ok", values={"model": r"models\boss_slash.mdx"}),
                    make_node_instance("act_play_effect", 940, 0, node_id="fx_miss", values={"model": r"models\not_exist.mdx"}),
                    make_node_instance("act_ui_open_layout", 1180, 0, node_id="ui_miss", values={"layout_id": "ghost_ui"}),
                    make_node_instance(
                        "get_data_table_value",
                        700,
                        220,
                        node_id="tbl",
                        values={"table_name": "weapons", "row_key": "I001", "field_name": "name"},
                    ),
                    make_node_instance("act_log_info", 1420, 0, node_id="lg"),
                ],
                "edges": [
                    make_edge_instance("ev", "then", "ci", "exec"),
                    make_edge_instance("ci", "then", "gi", "exec"),
                    make_edge_instance("ev", "unit", "gi", "unit"),
                    make_edge_instance("gi", "then", "fx_ok", "exec"),
                    make_edge_instance("fx_ok", "then", "fx_miss", "exec"),
                    make_edge_instance("fx_miss", "then", "ui_miss", "exec"),
                    make_edge_instance("ui_miss", "then", "lg", "exec"),
                    make_edge_instance("tbl", "value", "lg", "text"),
                ],
            }
            res = compile_blueprint(doc)
            self.assertTrue(res.ok, res.errors)
            self.assertIn("cj.CreateItem(ID2I('afac')", res.code)
            self.assertIn("cj.UnitAddItemById(", res.code)
            self.assertIn("_data_get_row('weapons', 'I001')", res.code)
            sim = simulate_blueprint(doc, project_root=proj)
            self.assertTrue(sim.ok, sim.error)
            self.assertTrue(any("圣光巨剑" in ln for ln in sim.logs), sim.logs)

            refs = extract_blueprint_resources(doc)
            self.assertIn(("fx_ok", r"models\boss_slash.mdx"), refs["models"])
            self.assertIn(("ci", "afac"), refs["objects"]["item"])

            diags = audit_blueprint_resources(doc, project_root=proj)
            diag_nodes = {d.node_id for d in diags}
            self.assertNotIn("fx_ok", diag_nodes)
            self.assertIn("fx_miss", diag_nodes)
            self.assertIn("ui_miss", diag_nodes)

            # 4) runner 启动前自动编译蓝图（封存态默认跳过；显式开启 WAR3PY_ENABLE_BLUEPRINT=1 时正常触发）+ 发布 staging 自动剔除设计期 src/blueprints/*.bp.json
            save_blueprint_file(proj / "src" / "blueprints" / "res_test_bp.bp.json", doc)
            cfg = StudioConfig(project_dir=str(proj))
            old_bp_env = os.environ.pop("WAR3PY_ENABLE_BLUEPRINT", None)
            try:
                self.assertFalse(_is_blueprints_newer_than_compiled(cfg))
                os.environ["WAR3PY_ENABLE_BLUEPRINT"] = "1"
                self.assertTrue(_is_blueprints_newer_than_compiled(cfg))
                self.assertTrue(_auto_compile_blueprints(cfg, force=False))
                self.assertFalse(_is_blueprints_newer_than_compiled(cfg))
                self.assertTrue((proj / "src" / "trigger" / "blueprints" / "res_test_bp.py").is_file())
                self.assertTrue(is_trigger_init_wired(proj))
            finally:
                if old_bp_env is None:
                    os.environ.pop("WAR3PY_ENABLE_BLUEPRINT", None)
                else:
                    os.environ["WAR3PY_ENABLE_BLUEPRINT"] = old_bp_env

            stage = Path(td) / "stage"
            _stage_release_scripts(proj, proj / "src", stage)
            self.assertFalse((stage / "blueprints").exists(), "设计期 src/blueprints/*.bp.json 不应打入发布版 scripts.dll")
            self.assertTrue((stage / "trigger" / "blueprints" / "res_test_bp.py").is_file(), "运行时 trigger/blueprints/*.py 必须保留")


class BlueprintQtSmokeTests(unittest.TestCase):
    def test_qt_blueprint_page_drag_spawn_undo_orphan_and_main_window(self) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.blueprint_page import QtBlueprintEditorPage
        from war3py_studio.qt_ui.main_window import War3PyMainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td)
            (proj / "src").mkdir()
            cfg = StudioConfig(project_dir=str(proj))
            page = QtBlueprintEditorPage(get_cfg=lambda: cfg)
            page.reload(force=True)
            app.processEvents()

            orig_nodes = len(page._doc["nodes"])
            orig_edges = len(page._doc["edges"])

            # 测试孤立节点告警标记
            page._spawn_node_at("act_log_info", 500, 500)
            page._refresh_code_preview()
            new_nid = page._doc["nodes"][-1]["id"]
            self.assertTrue(page._node_items[new_nid].is_unreachable)

            # 测试检查器参数编辑可撤销
            page._update_pin_value(new_nid, "text", "新日志内容")
            self.assertEqual(page._doc["nodes"][-1]["values"]["text"], "新日志内容")
            page.undo()
            self.assertNotEqual(page._doc["nodes"][-1]["values"]["text"], "新日志内容")

            # 测试 UE 风格拖线空白处自动建节点并连线（且单步可撤销）
            before_n = len(page._doc["nodes"])
            before_e = len(page._doc["edges"])
            page._spawn_and_connect("act_camera_shake", 900, 500, "exec", new_nid, "then", False)
            self.assertEqual(len(page._doc["nodes"]), before_n + 1)
            self.assertEqual(len(page._doc["edges"]), before_e + 1)
            page.undo()
            self.assertEqual(len(page._doc["nodes"]), before_n)
            self.assertEqual(len(page._doc["edges"]), before_e)

            # 测试一键接入 trigger/__init__.py
            page._wire_trigger_entry()
            self.assertTrue(is_trigger_init_wired(proj))
            self.assertIn("已接入", page.btn_wire_trigger.text())

            # UE5 特性 1：注释分组框创建 + 改色 + 撤销
            page._node_items[new_nid].setSelected(True)
            page.create_comment_from_selection()
            self.assertEqual(len(page._doc.get("comments", [])), 1)
            cid = page._doc["comments"][0]["id"]
            page._set_comment_color(cid, "#10B981")
            self.assertEqual(page._doc["comments"][0]["color"], "#10B981")

            # UE5 特性 2：双击连线插入中继点 Reroute + 单步撤销
            e0_id = page._doc["edges"][0]["id"]
            n_before_rr = len(page._doc["nodes"])
            e_before_rr = len(page._doc["edges"])
            page._split_edge_with_reroute(e0_id, 260.0, 140.0)
            self.assertEqual(len(page._doc["nodes"]), n_before_rr + 1)
            self.assertEqual(len(page._doc["edges"]), e_before_rr + 1)
            page.undo()
            self.assertEqual(len(page._doc["nodes"]), n_before_rr)

            # UE5 特性 3：Alt 切线刀批量剪断连线 + 撤销
            page._slice_edges([e0_id])
            self.assertEqual(len(page._doc["edges"]), e_before_rr - 1)
            page.undo()
            self.assertEqual(len(page._doc["edges"]), e_before_rr)

            # UE5 特性 4：Q 键对齐节点 & Ctrl+F 蓝图内搜索
            all_nids = list(page._node_items.keys())[:2]
            page.scene.clearSelection()
            for nid in all_nids:
                page._node_items[nid].setSelected(True)
            page.align_selected_nodes()
            page._open_find_bar()
            page._on_find_text_changed("金币")
            self.assertGreaterEqual(len(page._find_matches), 1)

            # UE5 特性 5：F9 断点 + 单步步进调试 + 炽橙色路径高亮 + 清除高亮 + 小地图渲染
            page.scene.clearSelection()
            page._node_items["n_gold"].setSelected(True)
            page.toggle_breakpoint_on_selected()
            self.assertIn("n_gold", page._breakpoints)
            sim = page.run_simulation()
            self.assertTrue(sim.ok)
            self.assertEqual(page._sim_current_node, "n_gold")
            page.step_simulation(1)
            self.assertNotEqual(page._sim_current_node, "n_gold")
            page.step_simulation(-1)
            self.assertEqual(page._sim_current_node, "n_gold")
            page.show_full_simulation()
            self.assertTrue(any(it.is_sim_active for it in page._node_items.values()))
            self.assertTrue(any(it.is_sim_active for it in page._edge_items.values()))

            # 收藏魔兽原生节点 + 跨蓝图剪贴板复制粘贴 + 可点击诊断验证
            self.assertTrue(page.toggle_favorite_node("war3_cj_SetUnitScale"))
            self.assertTrue((proj / "src" / "blueprints" / "favorites.json").is_file())
            page._refresh_code_preview()
            self.assertTrue(page.diag_list.count() >= 1)
            page._on_diagnostic_clicked(page.diag_list.item(0))
            page.scene.clearSelection()
            page._node_items[new_nid].setSelected(True)
            page._copy_selected()
            n_before_clip = len(page._doc["nodes"])
            page._paste_clipboard()
            self.assertEqual(len(page._doc["nodes"]), n_before_clip + 1)

            # 测试魔兽原生/BJ/AI 节点生成、全量懒加载目录展开、多词搜索、内联改值与自定义节点编辑器离屏校验
            page._spawn_node_at("war3_cj_SetUnitScale", 640, 320)
            page._spawn_node_at("war3_bj_BJDebugMsg", 920, 320)
            page._spawn_var_at("gold_bonus", 920, 480, True)
            self.assertTrue(any(n["type"] == "war3_cj_SetUnitScale" for n in page._doc["nodes"]))
            self.assertTrue(any(n["type"] == "war3_bj_BJDebugMsg" for n in page._doc["nodes"]))
            self.assertTrue(any(n["type"] == "var_set" for n in page._doc["nodes"]))

            # 验证默认「全部」模式下四大魔兽原生库均可见，展开即懒加载子分组
            page._set_palette_scope("all")
            top_labels = [page.palette_tree.topLevelItem(i).text(0) for i in range(page.palette_tree.topLevelItemCount())]
            self.assertTrue(any("common.j" in t for t in top_labels), top_labels)
            self.assertTrue(any("blizzard.j" in t for t in top_labels), top_labels)
            self.assertTrue(any("common.ai" in t for t in top_labels), top_labels)
            for i in range(page.palette_tree.topLevelItemCount()):
                it = page.palette_tree.topLevelItem(i)
                if "blizzard.j" in it.text(0):
                    page._on_palette_item_expanded(it)
                    self.assertGreater(it.childCount(), 5)
                    break

            # 验证多词搜索与 BJ 快捷胶囊切换
            page.palette_search.setText("伤害 单位")
            self.assertGreater(page.palette_tree.topLevelItemCount(), 0)
            page.palette_search.setText("")
            page.palette_scope_combo.setCurrentIndex(1)
            self.assertGreater(page.palette_tree.topLevelItemCount(), 5)

            # 验证内联引脚编辑器弹窗（枚举下拉）
            from war3py_studio.qt_ui.blueprint_page import InlinePinEditorPopup
            nd_dmg = page._resolve_node_def("war3_cj_UnitDamageTarget")
            assert nd_dmg is not None
            p_atk = next(p for p in nd_dmg.inputs if p.name == "attackType")
            ipop = InlinePinEditorPopup(page, p_atk, "ATTACK_TYPE_HERO")
            ipop._commit()
            self.assertEqual(ipop.result_value, "ATTACK_TYPE_HERO")
            ipop.close()
            ipop.deleteLater()

            # 验证资源浏览器弹窗（模型/音效/贴图范围切换与选择）
            from war3py_studio.blueprint import scan_project_assets
            from war3py_studio.qt_ui.blueprint_page import BlueprintAssetPickerDialog

            adlg = BlueprintAssetPickerDialog(
                page,
                "model",
                scan_project_assets(proj, None, "model"),
                r"Abilities\Spells\Human\HolyBolt\HolyBoltSpecialArt.mdl",
                project_root=proj,
            )
            self.assertGreater(adlg.list_widget.count(), 10)
            adlg._on_accept()
            self.assertTrue(adlg.selected_path.endswith(".mdl"))
            adlg.close()
            adlg.deleteLater()

            from war3py_studio.qt_ui.blueprint_custom_node_dialog import CustomNodeEditorDialog

            cdlg = CustomNodeEditorDialog(page, project_root=proj)
            cdlg._on_save()
            self.assertIsNotNone(cdlg.result_spec)
            cdlg.close()
            cdlg.deleteLater()
            pm = page.minimap.grab()
            self.assertFalse(pm.isNull())
            page.clear_simulation_highlight()
            self.assertFalse(any(it.is_sim_active for it in page._node_items.values()))

            page.auto_layout()

            # 验证多节点框选拖动合并为单步 Undo
            undo_before = len(page._undo_stack)
            page._on_node_drag_started()
            page._on_node_drag_started()
            page._on_node_drag_started()
            page._on_node_drag_finished()
            self.assertEqual(len(page._undo_stack), undo_before + 1)

            # 验证代码预览点击行号反向选中画布节点
            self.assertIsNotNone(page._last_compile)
            assert page._last_compile is not None
            self.assertTrue(bool(page._last_compile.node_line_map))
            target_nid, (s_ln, _e_ln) = next(iter(page._last_compile.node_line_map.items()))
            page.scene.clearSelection()
            block = page.code_preview.document().findBlockByLineNumber(max(0, s_ln - 1))
            cur = page.code_preview.textCursor()
            cur.setPosition(block.position())
            page.code_preview.setTextCursor(cur)
            page._on_code_preview_cursor_changed(force=True)
            self.assertTrue(page._node_items[target_nid].isSelected())

            self.assertTrue(page.save_now())
            self.assertTrue((proj / "src" / "blueprints" / "kill_reward.bp.json").is_file())
            self.assertTrue((proj / "src" / "trigger" / "blueprints" / "kill_reward.py").is_file())
            page.close()
            page.deleteLater()
            app.processEvents()

            # 主窗口标签页切换 + UI 设计器 ↔ 蓝图双向跳转联动验证
            from war3py_studio.ui_designer.schema import create_default_widget, save_layout_file

            ui_dir = proj / "src" / "ui_layouts"
            ui_dir.mkdir(parents=True, exist_ok=True)
            w_root = create_default_widget("panel", "root", w=420, h=220)
            w_btn = create_default_widget("button", "btn_go", parent_id="root")
            w_btn["action_mode"] = "sync"
            w_btn["action"] = "ui:test_jump_sync"
            save_layout_file(ui_dir / "demo_hud.ui.json", {"id": "demo_hud", "name": "演示HUD", "widgets": [w_root, w_btn]})

            # 默认封存态验证：主窗口不展示蓝图标签页，且 build_exe.py 显式排除蓝图模块
            old_bp_env = os.environ.pop("WAR3PY_ENABLE_BLUEPRINT", None)
            try:
                win_shelved = War3PyMainWindow(cfg)
                self.assertNotIn("blueprint", win_shelved._nav_btns)
                win_shelved.close()
                win_shelved.deleteLater()
                app.processEvents()

                build_py = (Path(__file__).resolve().parent.parent / "build_exe.py").read_text(encoding="utf-8")
                self.assertIn("war3py_studio.blueprint", build_py)
                self.assertIn("--exclude-module", build_py)

                # 显式开启 WAR3PY_ENABLE_BLUEPRINT=1 时，主窗口标签页与 UI ↔ 蓝图双向跳转恢复可用
                os.environ["WAR3PY_ENABLE_BLUEPRINT"] = "1"
                win = War3PyMainWindow(cfg)
                self.assertIn("blueprint", win._nav_btns)
                win.switch_page("blueprint")
                app.processEvents()
                self.assertIn("blueprint", win._pages)
                # 1) UI 设计器 → 蓝图：自动在当前蓝图新建并选中 event_ui_sync_click 节点
                win._on_jump_to_blueprint_ui_event("ui:test_jump_sync", "sync")
                app.processEvents()
                bp_page = win._pages["blueprint"]
                self.assertTrue(
                    any(n["type"] == "event_ui_sync_click" and n["values"].get("sync_key") == "ui:test_jump_sync" for n in bp_page._doc["nodes"])
                )
                # 2) 蓝图 → UI 设计器：自动切到 UI 设计器并打开 demo_hud.ui.json
                win._on_jump_to_ui_layout("demo_hud")
                app.processEvents()
                ui_page = win._pages["ui_designer"]
                self.assertEqual(ui_page._doc.get("id"), "demo_hud")
                self.assertTrue(bp_page.save_now())
                win.close()
                win.deleteLater()
                app.processEvents()
            finally:
                if old_bp_env is None:
                    os.environ.pop("WAR3PY_ENABLE_BLUEPRINT", None)
                else:
                    os.environ["WAR3PY_ENABLE_BLUEPRINT"] = old_bp_env


if __name__ == "__main__":
    unittest.main()
