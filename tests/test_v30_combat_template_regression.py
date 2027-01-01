# -*- coding: utf-8 -*-
"""v3.0 开放模板仓战斗内核、F8 状态机与 10ms 动画机回归门禁测试。

覆盖范围：
1. 双仓隔离与卫生红线：零私有路径/本机用户名泄露、零 `MHSyncEvent_*` 死引用、
   `c02_buff` 零 `kk_buff_func`、`c21_l2_combat_kernel` 零引擎耦合符号；
2. Stage 0 F8：`STUN` 彻底废除 `PauseUnit`，改用可插拔禁移动回调/端口 + 中断施法 +
   解控技放行 + 末尾 150ms 预输入 + 多源最大剩余时长 + 保底 300ms 韧性；
3. Stage 2 模板 `m23_animator`：10ms 单时钟对齐、`CANCELABLE` 自动降级 `"managed"`、
   顿帧 40ms 联锁（骨骼/时间轴/视觉端口同步冻结恢复）与对象池 `reset_for_pool`；
4. Stage 2 模板 `c21_l2_combat_kernel` + `m23_animator` + `HeadlessSimAdapter`：
   64 位纯无头模式 3,000 Tick 双机独立实例位级确定性对拍（每 50 帧与终帧哈希 100% 一致）。
"""
from __future__ import annotations

import ast
import os
import re
import sys
import unittest
from pathlib import Path
from typing import Any, List, Tuple

STUDIO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_BASE = STUDIO_ROOT / "tools" / "templates" / "project_base"

if str(PROJECT_BASE) not in sys.path:
    sys.path.insert(0, str(PROJECT_BASE))

from combat.c02_buff import BuffManager, BuffSpec, set_default_feedback_port
from combat.c09_command import CommandExecutor, _resolve_player_slot as cmd_resolve_player_slot
from combat.c12_state import (
    MIN_TENACITY_DURATION_MS,
    StateManager,
    UnitState,
    apply_tenacity_duration,
    reset_state_hooks_for_test,
    unit_can_cast,
)
from combat.c21_l2_combat_kernel import (
    AttackPhase,
    DamageKind,
    DamageRequest,
    DisplacementPriority,
    L2CombatKernel,
    L2SkillSpec,
    _resolve_player_slot as l2_resolve_player_slot,
)
from core.m01_backend import MockBackend, get_backend, set_backend
from core.m05_timer import reset_for_test as reset_timer_for_test, tick_ms
from core.m23_animator import (
    ANIM_TICK_INTERVAL_MS,
    AnimClip,
    Animator,
    BLEND_CANCEL_COMBO,
    DummyAnimTarget,
    animator_manager,
    create_hybrid_graph,
    resolve_phase_lock_mode,
)
from core.m25_engine_ports import (
    CombatInputPacket,
    FLAG_BUFFERABLE,
    HeadlessSimAdapter,
    InputOp,
    encode_combat_packet_b64,
)


class _StubUnit:
    """轻量离线单元测试单位桩（带属性修饰器与可选动画机）。"""

    def __init__(self, handle_id: int, *, tenacity: float = 0.0) -> None:
        self.handle_id = int(handle_id)
        self.entity_id = int(handle_id)
        self.game_ref = int(handle_id)
        self.is_destroyed = False
        self.tenacity = float(tenacity)
        self.modifiers: dict[str, dict[str, float]] = {}
        self._next_mid = 1
        self.animator: Any = None

    def add_modifier(
        self,
        values: dict[str, float],
        *,
        source: str = "",
        modifier_id: str | None = None,
    ) -> str:
        _ = source
        mid = modifier_id or f"m{self._next_mid}"
        self._next_mid += 1
        self.modifiers[mid] = dict(values)
        return mid

    def remove_modifier(self, modifier_id: str) -> None:
        self.modifiers.pop(modifier_id, None)


class _SpyPauseBackend(MockBackend):
    """监控是否发生任何 PauseUnit 调用的 MockBackend 子类。"""

    def __init__(self) -> None:
        super().__init__()
        self.pause_calls: List[Tuple[Any, bool]] = []
        self.disable_move_calls: List[Tuple[Any, bool]] = []

    def pause_unit(self, uref: Any, flag: bool) -> None:
        self.pause_calls.append((uref, bool(flag)))
        super().pause_unit(uref, flag)

    def set_unit_move_disabled(self, uref: Any, disabled: bool) -> bool:
        self.disable_move_calls.append((uref, bool(disabled)))
        return super().set_unit_move_disabled(uref, disabled)


class _MockTimeline:
    """模拟时间轴顿帧联锁对象。"""

    def __init__(self) -> None:
        self.frozen: bool = False
        self.transitions: List[bool] = []

    def set_hitstop(self, frozen: bool) -> None:
        self.frozen = bool(frozen)
        self.transitions.append(bool(frozen))


class _CleanseSkillStub:
    def __init__(self, *, can_cast_while_cc: bool = False, can_cleanse_suppress: bool = False) -> None:
        self.can_cast_while_cc = can_cast_while_cc
        self.can_cleanse_suppress = can_cleanse_suppress


class TestV30CombatTemplateRegression(unittest.TestCase):
    def setUp(self) -> None:
        self._orig_backend = get_backend()
        reset_timer_for_test()
        reset_state_hooks_for_test()
        set_default_feedback_port(None)
        animator_manager.clear()

    def tearDown(self) -> None:
        set_backend(self._orig_backend)
        reset_timer_for_test()
        reset_state_hooks_for_test()
        set_default_feedback_port(None)
        animator_manager.clear()

    # ------------------------------------------------------------------
    # 1. 双仓隔离、卫生红线与零引擎死引用校验
    # ------------------------------------------------------------------

    def test_template_hygiene_no_private_paths_or_dead_sync_refs(self) -> None:
        # 动态收集外层父目录与当前登录用户名（不在开放仓源码中硬编码任何私有路径）
        forbidden_dynamic_tokens: List[str] = []
        home_user = Path.home().name
        if len(home_user) >= 3:
            forbidden_dynamic_tokens.append(home_user)
        env_user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
        if len(env_user) >= 3 and env_user not in forbidden_dynamic_tokens:
            forbidden_dynamic_tokens.append(env_user)
        parent_dir = STUDIO_ROOT.parent
        if parent_dir.name and parent_dir.name.lower() not in ("studio", "src", "repo", "work"):
            forbidden_dynamic_tokens.append(parent_dir.name)
        if parent_dir.exists():
            try:
                for sibling in parent_dir.iterdir():
                    if sibling.is_dir() and sibling != STUDIO_ROOT and "reconstruction" in sibling.name.lower():
                        forbidden_dynamic_tokens.append(sibling.name)
            except OSError:
                pass

        win_user_path_re = re.compile(r"(?i)[A-Za-z]:[/\\]Users[/\\][^/\\\s'\"]+")
        dead_mh_sync_re = re.compile(r"\bMHSyncEvent_[A-Za-z0-9_]+\b")

        py_files = sorted(PROJECT_BASE.rglob("*.py"))
        self.assertGreater(len(py_files), 20, "project_base template files missing")

        for fp in py_files:
            raw = fp.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM in {fp}")
            text = raw.decode("utf-8")
            self.assertIsNone(win_user_path_re.search(text), f"Local user path leaked in {fp}")
            for tok in forbidden_dynamic_tokens:
                self.assertNotIn(tok, text, f"Private host/workspace token leaked in {fp}")

        # core/ 与 combat/ 目录下严格零 MHSyncEvent_* 死引用
        for sub in ("core", "combat"):
            for fp in sorted((PROJECT_BASE / sub).glob("*.py")):
                text = fp.read_text(encoding="utf-8")
                self.assertIsNone(
                    dead_mh_sync_re.search(text),
                    f"Dead MHSyncEvent_* reference found in {fp.relative_to(PROJECT_BASE)}",
                )

        # c02_buff.py 彻底剥离 kk_buff_func / kk_call
        c02_text = (PROJECT_BASE / "combat" / "c02_buff.py").read_text(encoding="utf-8")
        self.assertNotIn("kk_buff_func", c02_text)
        self.assertNotIn("kk_call", c02_text)

        # c12_state.py 与 m23_animator.py 的 AST 中严格零 PauseUnit / pause_unit 调用
        for rel in ("combat/c12_state.py", "core/m23_animator.py"):
            src = (PROJECT_BASE / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn = node.func
                    call_name = fn.attr if isinstance(fn, ast.Attribute) else (fn.id if isinstance(fn, ast.Name) else "")
                    self.assertNotIn(
                        call_name,
                        ("PauseUnit", "pause_unit"),
                        f"Forbidden PauseUnit/pause_unit call in {rel}:{getattr(node, 'lineno', 0)}",
                    )

        # c21_l2_combat_kernel.py 严格零引擎耦合符号（零 cj / in_war3 / kk_call / mh_call / japi_call）
        c21_src = (PROJECT_BASE / "combat" / "c21_l2_combat_kernel.py").read_text(encoding="utf-8")
        c21_tree = ast.parse(c21_src, filename="combat/c21_l2_combat_kernel.py")
        forbidden_names = {"cj", "in_war3", "kk_call", "mh_call", "japi_call", "PauseUnit"}
        for node in ast.walk(c21_tree):
            if isinstance(node, ast.Name):
                self.assertNotIn(node.id, forbidden_names, f"Engine symbol {node.id} leaked into c21")
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    self.assertNotIn(alias.name, forbidden_names, f"Engine import {alias.name} in c21")

    # ------------------------------------------------------------------
    # 2. Stage 0 F8：STUN 废除 PauseUnit + 解控/预输入/多源最大剩余/韧性
    # ------------------------------------------------------------------

    def test_f8_stun_never_calls_pause_unit_and_handles_cleanse_preinput_tenacity(self) -> None:
        spy = _SpyPauseBackend()
        set_backend(spy)
        pref = spy.get_player_refs()[0]
        uref = spy.create_unit(pref, 0x4870616C, 0.0, 0.0, 0.0)

        unit = _StubUnit(uref, tenacity=0.5)
        anim_target = DummyAnimTarget(uref, unit)
        unit.animator = Animator(anim_target, graph=create_hybrid_graph(), auto_register=False)

        move_locks: List[bool] = []
        interrupts: List[str] = []
        sm = StateManager(
            unit,
            disable_move_handler=lambda _u, disabled: move_locks.append(bool(disabled)),
            interrupt_handler=lambda _u, st: interrupts.append(str(st)),
        )
        setattr(unit, "_state_mgr", sm)

        # 施加两个重叠眩晕源：src_a 1000ms（50% 韧性 -> 500ms），src_b 400ms（50% 韧性 -> 保底 300ms）
        self.assertTrue(sm.add_state(UnitState.STUN, source="src_a", duration_ms=1000))
        self.assertTrue(sm.add_state(UnitState.STUN, source="src_b", duration_ms=400))

        self.assertEqual(spy.pause_calls, [], "STUN must NEVER invoke PauseUnit")
        self.assertEqual(move_locks, [True])
        self.assertIn("stun", interrupts)
        self.assertEqual(unit.animator.state_name, "stun")
        self.assertFalse(sm.can_move())
        self.assertFalse(sm.can_attack())
        self.assertFalse(sm.can_cast())
        self.assertEqual(sm.remaining_ms(UnitState.STUN), 500)

        # 解控技放行，普通技拒收
        normal_skill = _CleanseSkillStub(can_cast_while_cc=False)
        cleanse_skill = _CleanseSkillStub(can_cast_while_cc=True)
        self.assertFalse(unit_can_cast(unit, skill=normal_skill))
        self.assertTrue(unit_can_cast(unit, skill=cleanse_skill))

        # 剩余 500ms 时不在 150ms 预输入窗口内
        self.assertFalse(sm.can_buffer_input(150))

        # 推进 300ms：src_b 到期，但 src_a 仍剩 200ms，STUN 与禁移动不可误解
        tick_ms(300)
        self.assertTrue(sm.has_state(UnitState.STUN))
        self.assertEqual(sm.remaining_ms(UnitState.STUN), 200)
        self.assertEqual(move_locks, [True])
        self.assertFalse(sm.can_buffer_input(150))

        # 再推进 100ms（剩余 100ms <= 150ms）：进入预输入放行窗口
        tick_ms(100)
        self.assertTrue(sm.has_state(UnitState.STUN))
        self.assertEqual(sm.remaining_ms(UnitState.STUN), 100)
        self.assertTrue(sm.can_buffer_input(150))

        # 再推进 100ms：src_a 到期，STUN 与禁移动成对解除
        tick_ms(100)
        self.assertFalse(sm.has_state(UnitState.STUN))
        self.assertTrue(sm.can_move())
        self.assertEqual(move_locks, [True, False])
        self.assertEqual(spy.pause_calls, [])

        # 韧性保底 300ms 与击飞/压制免疫韧性验证
        self.assertEqual(apply_tenacity_duration(UnitState.STUN, 1000, 0.8), MIN_TENACITY_DURATION_MS)
        self.assertEqual(apply_tenacity_duration(UnitState.KNOCKUP, 1000, 0.8), 1000)
        self.assertEqual(apply_tenacity_duration(UnitState.SUPPRESS, 1000, 0.8), 1000)

        # 解控清除 STUN 但不清除 SUPPRESS
        sm.add_state(UnitState.STUN, source="s_cleanse", duration_ms=1000, apply_tenacity=False)
        sm.add_state(UnitState.SUPPRESS, source="s_sup", duration_ms=1000)
        self.assertFalse(sm.can_cast(skill=cleanse_skill))
        cleared = sm.cleanse_cc()
        self.assertIn("stun", cleared)
        self.assertNotIn("suppress", cleared)
        self.assertTrue(sm.has_state(UnitState.SUPPRESS))
        sm.clear()
        self.assertEqual(spy.pause_calls, [])

        # 验证 IUnitShellPort 接入路径同样零 PauseUnit
        sim = HeadlessSimAdapter()
        eid = sim.create_unit("hero", 0, 100.0, 100.0, 0.0)
        u2 = _StubUnit(eid)
        sm2 = StateManager(u2, shell_port=sim.shell)
        sm2.add_state(UnitState.STUN, source="port_test", duration_ms=200)
        self.assertTrue(sim._entities[eid].move_disabled)
        tick_ms(200)
        self.assertFalse(sim._entities[eid].move_disabled)
        self.assertEqual(spy.pause_calls, [])

    def test_c02_buff_without_kk_buff_func_routes_feedback_port(self) -> None:
        sim = HeadlessSimAdapter()
        eid = sim.create_unit("hero", 0, 0.0, 0.0, 0.0)
        u = _StubUnit(eid)
        bm = BuffManager(u, feedback_port=sim.feedback)
        spec = BuffSpec(
            buff_id="frenzy",
            name="Frenzy",
            duration_ms=500,
            max_stacks=3,
            modifiers={"attack_speed": 0.2},
            states=(UnitState.UNSTOPPABLE.value,),
        )
        self.assertFalse(hasattr(spec, "kk_buff_func"))
        inst = bm.add(spec, stacks=1)
        self.assertIsNotNone(inst)
        self.assertIn((eid, "frenzy"), sim.buff_icons)
        self.assertEqual(sim.buff_icons[(eid, "frenzy")][1], 1)

        bm.add(spec, stacks=1)
        self.assertEqual(sim.buff_icons[(eid, "frenzy")][1], 2)

        self.assertTrue(bm.remove("frenzy"))
        self.assertNotIn((eid, "frenzy"), sim.buff_icons)

        # 无端口时静默兼容
        bm_plain = BuffManager(_StubUnit(9999))
        self.assertIsNotNone(bm_plain.add(spec))
        self.assertTrue(bm_plain.remove("frenzy"))

    # ------------------------------------------------------------------
    # 3. 模板 m23_animator：10ms 单时钟 / CANCELABLE 降级 / 顿帧联锁 / 对象池清态
    # ------------------------------------------------------------------

    def test_m23_animator_10ms_cancelable_hitstop_interlock_and_pool_reset(self) -> None:
        self.assertEqual(ANIM_TICK_INTERVAL_MS, 10)
        self.assertEqual(animator_manager.tick_interval_ms, 10)

        # 永久锁定 deterministic=True
        dummy_err = DummyAnimTarget(target_id=7001)
        with self.assertRaises(ValueError):
            Animator(dummy_err, deterministic=False, auto_register=False)
        with self.assertRaises(ValueError):
            Animator(dummy_err, sync_progress_from_target=True, auto_register=False)

        # 四阶段锁映射：绝无 hard，CANCELABLE 降级为 managed
        self.assertEqual(resolve_phase_lock_mode("IDLE"), "none")
        self.assertEqual(resolve_phase_lock_mode("STARTUP", can_move_during_startup=False), "soft")
        self.assertEqual(resolve_phase_lock_mode("STARTUP", can_move_during_startup=True), "managed")
        self.assertEqual(resolve_phase_lock_mode("CANCELABLE"), "managed")

        sim = HeadlessSimAdapter()
        eid = sim.create_unit("hero", 0, 0.0, 0.0, 0.0)
        target = DummyAnimTarget(target_id=eid)
        graph = create_hybrid_graph(
            attack_clip=AnimClip(name="attack", duration_ms=400, loop=False),
        )
        anim = Animator(target, graph=graph, visual_port=sim.anim, entity_id=eid, auto_register=True)
        timeline = _MockTimeline()
        anim.attach_timeline_interlock(timeline)

        # 初始休眠
        self.assertTrue(anim.is_sleeping)
        self.assertEqual(anim.current_lock_mode, "none")

        # 触发普攻：前摇 soft 锁（cancel_after=0.65 -> 260ms）
        anim.set_trigger("attack", evaluate_now=True)
        self.assertEqual(anim.state_name, "attack")
        self.assertEqual(anim.current_lock_mode, "soft")
        self.assertEqual(target.control_lock, "soft")
        self.assertFalse(anim.is_cancelable)

        # 推进 100ms（10 帧 x 10ms），进度到达 0.25，仍为 soft
        for _ in range(10):
            animator_manager.tick(10)
        self.assertAlmostEqual(anim.progress, 0.25, places=6)
        self.assertEqual(anim.current_lock_mode, "soft")

        # 触发 40ms 顿帧（4 x 10ms）：动画进度 + 时间轴联锁 + IAnimVisualPort 同步冻结
        anim.hitstop(40)
        self.assertTrue(anim.is_in_hitstop)
        self.assertTrue(timeline.frozen)
        self.assertEqual(sim._anim_states[eid].speed_q16, 0)
        self.assertTrue(sim._anim_states[eid].hitstop_frozen)

        for tick_idx in range(4):
            animator_manager.tick(10)
            self.assertAlmostEqual(anim.progress, 0.25, places=6, msg=f"Progress moved during hitstop tick {tick_idx}")

        # 第 4 帧结束同步恢复
        self.assertFalse(anim.is_in_hitstop)
        self.assertFalse(timeline.frozen)
        self.assertEqual(timeline.transitions, [True, False])
        self.assertFalse(sim._anim_states[eid].hitstop_frozen)

        # 动态攻速变轨至 2.0x：保持进度连续并推进至 CANCELABLE（0.65）
        anim.set_active_speed(2.0)
        self.assertAlmostEqual(anim.progress, 0.25, places=6)
        # 需要 (0.65 - 0.25) * 400 / 2.0 = 80ms = 8 ticks
        for _ in range(8):
            animator_manager.tick(10)
        self.assertGreaterEqual(anim.progress, 0.65)
        self.assertTrue(anim.is_cancelable)
        self.assertEqual(anim.current_lock_mode, "managed")
        self.assertEqual(target.control_lock, "managed")

        # 走 A 取消后摇：秒回基态且 blend_time = BLEND_CANCEL_COMBO
        self.assertTrue(anim.cancel_for_move())
        self.assertEqual(anim.state_name, "native")
        self.assertEqual(anim.current_lock_mode, "none")
        self.assertAlmostEqual(target.blend_time, BLEND_CANCEL_COMBO, places=5)

        # 再次进入攻击并触发顿帧后直接对象池回收：成对释放锁、联锁解冻、清空视觉状态并休眠
        anim.set_trigger("attack", evaluate_now=True)
        anim.hitstop(50)
        self.assertTrue(timeline.frozen)
        self.assertTrue(animator_manager.reset_for_pool(eid))
        self.assertFalse(timeline.frozen)
        self.assertEqual(anim.state_name, "native")
        self.assertEqual(anim.current_lock_mode, "none")
        self.assertEqual(target.control_lock, "none")
        self.assertTrue(anim.is_sleeping)
        self.assertNotIn(eid, sim._anim_states)

    # ------------------------------------------------------------------
    # 4. 模板 10ms 动画机 + L2 战斗内核：64 位无头 3,000 帧双机确定性对拍
    # ------------------------------------------------------------------

    @staticmethod
    def _build_dual_match_instance(seed: int = 0x51A7C0DE) -> Tuple[L2CombatKernel, HeadlessSimAdapter, dict[str, Any]]:
        sim = HeadlessSimAdapter()
        kernel = L2CombatKernel(sim, seed=seed, coalesce_window_ms=20)
        sim.add_obstacle(1, 520.0, 260.0, 40.0)

        # 阵营 0：蓝方英雄（近战走 A + Q 闪 + 洁净解控 + 护盾/免死）+ 蓝方远程射手（5000 码/s 高速 CCD 弹道）
        h_blue = kernel.spawn_unit(
            owner_slot=0,
            team_id=0,
            x=100.0,
            y=100.0,
            unit_type="paladin",
            is_hero=True,
            base_max_hp=2400.0,
            base_max_mana=1000.0,
            base_attack_damage=95.0,
            base_attack_speed=1.35,
            base_attack_range=150.0,
            base_move_speed=360.0,
            base_armor=35.0,
            base_crit_chance=0.30,
            base_lifesteal=0.15,
            base_tenacity=0.40,
            melee_cleave_half_angle=0.55,
            attack_hitstop_ms=40,
        )
        h_blue_anim = Animator(DummyAnimTarget(h_blue.entity_id), auto_register=False)
        kernel.attach_animator(h_blue.entity_id, h_blue_anim)

        h_archer = kernel.spawn_unit(
            owner_slot=0,
            team_id=0,
            x=20.0,
            y=180.0,
            unit_type="archer",
            is_hero=True,
            is_ranged=True,
            proj_speed=5000.0,
            proj_radius=28.0,
            base_max_hp=1600.0,
            base_attack_damage=75.0,
            base_attack_speed=1.45,
            base_attack_range=550.0,
            base_move_speed=340.0,
            base_armor_pen_pct=0.25,
            base_crit_chance=0.35,
        )

        # Q 技能（CASTER_LOCAL，支持 Q 闪改变生效圆心）
        kernel.register_skill(
            h_blue.entity_id,
            L2SkillSpec(
                skill_id="q_slam",
                slot=1,
                cooldown_ms=1200,
                mana_cost=40.0,
                startup_ms=120,
                backswing_ms=100,
                hitstop_ms=40,
                anchor_mode="CASTER_LOCAL",
                delivery="CIRCLE",
                radius=220.0,
                damage=180.0,
                damage_kind=DamageKind.MAGIC,
                apply_cc="stun",
                apply_cc_ms=450,
            ),
        )
        # F 闪现（前摇期并行瞬发，实现 Q 闪）
        kernel.register_skill(
            h_blue.entity_id,
            L2SkillSpec(
                skill_id="flash",
                slot=2,
                cooldown_ms=2500,
                mana_cost=0.0,
                startup_ms=0,
                backswing_ms=0,
                instant_during_windup=True,
                cast_while_moving=True,
                cancel_attack_windup=False,
                delivery="BLINK",
                dash_distance=240.0,
            ),
        )
        # W 解控 + 护盾 + 免死 + 重置普攻
        kernel.register_skill(
            h_blue.entity_id,
            L2SkillSpec(
                skill_id="w_cleanse_aegis",
                slot=3,
                cooldown_ms=2000,
                mana_cost=30.0,
                startup_ms=0,
                backswing_ms=60,
                cast_while_moving=True,
                can_cast_while_cc=True,
                reset_attack_cd=True,
                cleanse_cc=True,
                delivery="SELF_BUFF",
                shield_amount=260.0,
                shield_kind="omni",
                shield_duration_ms=2500,
                death_immune_ms=800,
            ),
        )
        # E 剑气 OBB 斩击（WORLD_POINT 锚点）
        kernel.register_skill(
            h_blue.entity_id,
            L2SkillSpec(
                skill_id="e_wave",
                slot=4,
                cooldown_ms=1500,
                mana_cost=35.0,
                startup_ms=80,
                backswing_ms=80,
                anchor_mode="WORLD_POINT",
                delivery="OBB",
                half_len=240.0,
                half_wid=80.0,
                damage=140.0,
                damage_kind=DamageKind.PHYSICAL,
                apply_knockback_dist=90.0,
                apply_knockback_ms=160,
            ),
        )

        # 阵营 1：红方 Boss（带反伤检验防递归）+ 60 只可回收小怪（10 帧均摊仇恨 + 0ms 回池）
        boss_red = kernel.spawn_unit(
            owner_slot=1,
            team_id=1,
            x=420.0,
            y=120.0,
            unit_type="boss",
            is_hero=True,
            base_max_hp=6500.0,
            base_max_mana=800.0,
            base_attack_damage=85.0,
            base_attack_speed=1.1,
            base_attack_range=160.0,
            base_move_speed=310.0,
            base_armor=40.0,
            base_magic_resist=30.0,
            base_reflect_pct=0.20,
        )
        kernel.add_shield(boss_red.entity_id, 150.0, kind="magic", duration_ms=4000)
        kernel.add_shield(boss_red.entity_id, 120.0, kind="omni", duration_ms=2000)
        kernel.add_shield(boss_red.entity_id, 100.0, kind="omni", duration_ms=0)

        # 给蓝方也加 15% 反伤，验证双方互殴反伤 is_reflect=True 绝不无限递归
        kernel.set_stat_bonus(h_blue.entity_id, "reflect_pct", 0.15)

        creeps: List[int] = []
        for idx in range(60):
            row = idx // 10
            col = idx % 10
            c = kernel.spawn_unit(
                owner_slot=1,
                team_id=1,
                x=260.0 + col * 38.0,
                y=40.0 + row * 42.0,
                unit_type="ghoul",
                is_hero=False,
                is_poolable=True,
                radius=24.0,
                base_max_hp=180.0 + (idx % 5) * 35.0,
                base_attack_damage=12.0,
                base_attack_speed=0.9,
                base_attack_range=90.0,
                base_move_speed=260.0,
                base_armor=8.0,
                base_fallback_pos=(100.0, 100.0),
            )
            c_anim = Animator(DummyAnimTarget(c.entity_id), auto_register=False)
            kernel.attach_animator(c.entity_id, c_anim)
            creeps.append(c.entity_id)

        refs = {
            "h_blue": h_blue.entity_id,
            "h_archer": h_archer.entity_id,
            "boss_red": boss_red.entity_id,
            "creeps": creeps,
            "h_blue_anim": h_blue_anim,
        }
        return kernel, sim, refs

    def _run_scripted_3000_ticks(self, seed: int = 0x51A7C0DE) -> Tuple[List[Tuple[int, str, str]], dict[str, Any]]:
        kernel, sim, refs = self._build_dual_match_instance(seed=seed)
        h_blue_id = refs["h_blue"]
        boss_id = refs["boss_red"]
        h_blue = kernel.units[h_blue_id]
        boss = kernel.units[boss_id]
        h_blue_anim = refs["h_blue_anim"]

        checkpoints: List[Tuple[int, str, str]] = []
        seq = 1
        q_flash_verified = False
        stun_cleanse_verified = False
        fog_drop_verified = False
        orbwalk_cancel_verified = False
        hitstop_lockstep_verified = False

        for tick in range(1, 3001):
            # Tick 1：射手与骑士同步 A 地板 / 集火
            if tick == 1:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.ATTACK_UNIT, 0, 0, seq, boss.x, boss.y, boss_id, unit_mask=0b11),
                    use_coalescer=False,
                )
                seq += 1

            # Tick 10~15：连续空地移动测试 20ms MoveCoalescer
            if tick in (10, 11):
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.MOVE, 0, 0, seq, 200.0 + tick * 5.0, 110.0, 0, unit_mask=0b01),
                    use_coalescer=True,
                )
                seq += 1
            if tick == 13:
                kernel.poll_local_coalescers()

            # Tick 30：启动 Q 前摇（CASTER_LOCAL，120ms），Tick 35 前摇中途闪现 -> 验证 Q 闪圆心随动！
            if tick == 30:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_POINT, 0, 1, seq, 320.0, 120.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1
            if tick == 35:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_POINT, 0, 2, seq, 360.0, 120.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1

            # Tick 80：眩晕蓝方英雄并立即验证解控技 W (can_cast_while_cc=True) 在眩晕下成功施放
            if tick == 80:
                kernel.apply_cc(h_blue_id, "stun", 700, source="boss_slam")
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_SELF, FLAG_BUFFERABLE, 3, seq, 0.0, 0.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1

            # Tick 110：蓝方高频率 A 地板 + 走 A 后摇右键取消
            if tick == 110:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.ATTACK_POINT, 0, 0, seq, 320.0, 120.0, 0, unit_mask=0b11),
                    use_coalescer=False,
                )
                seq += 1

            # 在普攻 BACKSWING 窗口发出右键移动验证走 A 取消
            if 120 <= tick <= 260 and not orbwalk_cancel_verified and h_blue.attack_phase == AttackPhase.BACKSWING:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.MOVE, 0, 0, seq, h_blue.x - 45.0, h_blue.y + 30.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1

            # Tick 280：Boss 入雾验证脱锁
            if tick == 280 and boss.alive:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.ATTACK_UNIT, 0, 0, seq, boss.x, boss.y, boss_id, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1
            if tick == 283 and boss.alive:
                sim.set_visibility(1 << 0, boss_id, False)
            if tick == 290:
                sim.set_visibility(1 << 0, boss_id, True)

            # Tick 320：嘲讽部分小怪并施放 OBB 剑气
            if tick == 320:
                for cid in refs["creeps"][:8]:
                    if kernel.units[cid].alive:
                        kernel.apply_taunt(cid, h_blue_id, 600)
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_POINT, 0, 4, seq, boss.x, boss.y, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1

            # 周期持续战斗指令覆盖 3,000 帧
            if tick > 350 and tick % 180 == 0:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.ATTACK_POINT, 0, 0, seq, 380.0, 120.0, 0, unit_mask=0b11),
                    use_coalescer=False,
                )
                seq += 1
            if tick > 400 and tick % 250 == 0:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_POINT, FLAG_BUFFERABLE, 1, seq, 380.0, 120.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1
            if tick > 450 and tick % 310 == 0:
                kernel.send_local_input(
                    0,
                    CombatInputPacket(InputOp.CAST_POINT, FLAG_BUFFERABLE, 4, seq, 420.0, 120.0, 0, unit_mask=0b01),
                    use_coalescer=False,
                )
                seq += 1

            # 在 tick==300 给蓝方施加致命伤害测试免死保底 hp==1.0
            if tick == 300 and h_blue.alive:
                h_blue.death_immune_until_tick = kernel.sim_tick + 20
                res_lethal = kernel.apply_damage(
                    DamageRequest(
                        source_id=boss_id,
                        target_id=h_blue_id,
                        raw_amount=99999.0,
                        kind=DamageKind.PHYSICAL,
                    )
                )
                self.assertTrue(res_lethal.death_prevented)
                self.assertAlmostEqual(h_blue.hp, 1.0, places=4)
                h_blue.hp = h_blue.max_hp

            # 步进恰好 1 帧 10ms
            prev_anim_prog = h_blue_anim.progress
            was_hitstop = h_blue.hitstop_ticks > 0
            kernel.step_tick(10)

            if was_hitstop and h_blue_anim.progress == prev_anim_prog:
                hitstop_lockstep_verified = True
            if tick == 82 and not h_blue.has_cc("stun") and h_blue.total_shield() > 0.0:
                stun_cleanse_verified = True
            if tick == 284 and h_blue.attack_target_id == 0:
                fog_drop_verified = True
            if 120 <= tick <= 265 and h_blue.move_target is not None and h_blue.attack_phase == AttackPhase.IDLE:
                orbwalk_cancel_verified = True

            if tick % 50 == 0:
                checkpoints.append((tick, kernel.compute_state_hash(), sim.compute_state_hash()))

        # 验证 Q 闪生效圆心已移至闪现后的坐标（> 300.0）
        q_releases = [rec for rec in kernel.skill_release_log if rec[2] == "q_slam"]
        if q_releases and q_releases[0][3] > 300.0:
            q_flash_verified = True

        summary = {
            "kills": len(kernel.kill_ledger),
            "dissolves": len(kernel.dissolve_events),
            "damage_events": len(kernel.damage_log),
            "q_flash_verified": q_flash_verified,
            "stun_cleanse_verified": stun_cleanse_verified,
            "fog_drop_verified": fog_drop_verified,
            "orbwalk_cancel_verified": orbwalk_cancel_verified,
            "hitstop_lockstep_verified": hitstop_lockstep_verified,
            "final_kernel_hash": kernel.compute_state_hash(),
            "final_sim_hash": sim.compute_state_hash(),
        }
        return checkpoints, summary

    def test_l2_kernel_and_10ms_animator_3000_tick_dual_machine_determinism(self) -> None:
        ck_a, sum_a = self._run_scripted_3000_ticks(seed=0x51A7C0DE)
        ck_b, sum_b = self._run_scripted_3000_ticks(seed=0x51A7C0DE)

        self.assertEqual(len(ck_a), 60)
        self.assertEqual(ck_a, ck_b, "Dual-machine 3,000-tick checkpoints diverged!")
        self.assertEqual(sum_a["final_kernel_hash"], sum_b["final_kernel_hash"])
        self.assertEqual(sum_a["final_sim_hash"], sum_b["final_sim_hash"])

        # 验证所有高阶战斗机制在 3,000 帧无头对拍中均真实触发
        self.assertGreater(sum_a["kills"], 10, f"Expected creep kills > 10, got {sum_a}")
        self.assertGreater(sum_a["dissolves"], 10, f"Expected 0ms pool recycles/dissolves > 10, got {sum_a}")
        self.assertGreater(sum_a["damage_events"], 100)
        self.assertTrue(sum_a["q_flash_verified"], "Q-Flash CASTER_LOCAL origin shift did not trigger")
        self.assertTrue(sum_a["stun_cleanse_verified"], "Cleanse under STUN did not trigger")
        self.assertTrue(sum_a["fog_drop_verified"], "Fog-of-war target drop-lock did not trigger")
        self.assertTrue(sum_a["orbwalk_cancel_verified"], "Backswing CANCELABLE orbwalk cancel did not trigger")
        self.assertTrue(sum_a["hitstop_lockstep_verified"], "Hitstop 10ms animator lockstep freeze did not trigger")

    # ------------------------------------------------------------------
    # 5. 真机 JASS player 句柄（0x100001 = 1048577）转 0..15 槽位回归验证
    # ------------------------------------------------------------------

    def test_jass_player_handle_0x100001_slot_resolution_for_move_and_qflash(self) -> None:
        import types
        from unittest.mock import patch
        import combat.c09_command as c09_mod
        import core.m25_engine_ports as m25_mod

        raw_handle_p0 = 0x100001  # 真实 1.27a JASS player 句柄（1048577）
        raw_handle_unknown = 0x999999

        # 无解析器/离线状态下：严禁把 0x100001 (1048577) 当成槽位返回，一律返回 -1
        self.assertEqual(l2_resolve_player_slot(raw_handle_p0), -1)
        self.assertEqual(cmd_resolve_player_slot(raw_handle_p0), -1)
        self.assertEqual(l2_resolve_player_slot(True), -1)
        self.assertEqual(l2_resolve_player_slot(False), -1)
        self.assertEqual(l2_resolve_player_slot(0), 0)
        self.assertEqual(l2_resolve_player_slot(15), 15)
        self.assertEqual(l2_resolve_player_slot(types.SimpleNamespace(index=2)), 2)
        self.assertEqual(l2_resolve_player_slot(types.SimpleNamespace(id=3)), 3)

        def _fake_get_player_id(handle: Any) -> int:
            if handle == raw_handle_p0:
                return 0
            return -1

        fake_cj = types.SimpleNamespace(GetPlayerId=_fake_get_player_id)

        # 场景 A：通过模拟 GetPlayerId(0x100001) -> 0，验证 L2CombatKernel._on_sync_packet 驱动移动与 CASTER_LOCAL Q 闪
        sim = HeadlessSimAdapter()
        kernel = L2CombatKernel(sim, seed=0x100001)
        hero = kernel.spawn_unit(
            owner_slot=0,
            team_id=0,
            x=100.0,
            y=100.0,
            unit_type="paladin",
            is_hero=True,
            base_move_speed=400.0,
        )
        kernel.register_skill(
            hero.entity_id,
            L2SkillSpec(
                skill_id="q_slam",
                slot=1,
                cooldown_ms=1000,
                startup_ms=100,
                backswing_ms=60,
                anchor_mode="CASTER_LOCAL",
                delivery="CIRCLE",
                radius=180.0,
                damage=100.0,
            ),
        )
        kernel.register_skill(
            hero.entity_id,
            L2SkillSpec(
                skill_id="flash",
                slot=2,
                cooldown_ms=2000,
                startup_ms=0,
                backswing_ms=0,
                instant_during_windup=True,
                cast_while_moving=True,
                delivery="BLINK",
                dash_distance=220.0,
            ),
        )

        with patch.object(m25_mod, "cj", fake_cj), patch.object(c09_mod, "cj", fake_cj):
            self.assertEqual(l2_resolve_player_slot(raw_handle_p0), 0)
            self.assertEqual(cmd_resolve_player_slot(raw_handle_p0), 0)
            self.assertEqual(l2_resolve_player_slot(raw_handle_unknown), -1)

            # 1) 未映射句柄 0x999999 必须被安全丢弃
            bad_pkt = CombatInputPacket(InputOp.MOVE, 0, 0, 1, 900.0, 900.0, 0, unit_mask=1)
            kernel._on_sync_packet(raw_handle_unknown, encode_combat_packet_b64(bad_pkt))
            kernel.run_ticks(5)
            self.assertAlmostEqual(hero.x, 100.0, places=3)

            # 2) 真实风格 0x100001 驱动 MOVE
            move_pkt = CombatInputPacket(InputOp.MOVE, 0, 0, 2, 260.0, 100.0, 0, unit_mask=1)
            kernel._on_sync_packet(raw_handle_p0, encode_combat_packet_b64(move_pkt))
            kernel.run_ticks(20)
            self.assertGreater(hero.x, 160.0, "0x100001 handle failed to drive hero MOVE")

            # 3) 真实风格 0x100001 经 CommandExecutor._on_l2_sync_packet 驱动 Q 闪（CASTER_LOCAL）
            cmd_exec = CommandExecutor()
            cmd_exec.bind_l2_kernel(kernel)
            q_pkt = CombatInputPacket(InputOp.CAST_POINT, 0, 1, 3, hero.x + 100.0, hero.y, 0, unit_mask=1)
            self.assertTrue(cmd_exec._on_l2_sync_packet(raw_handle_p0, encode_combat_packet_b64(q_pkt)))
            self.assertFalse(cmd_exec._on_l2_sync_packet(raw_handle_unknown, encode_combat_packet_b64(q_pkt)))
            kernel.run_ticks(4)
            flash_target_x = hero.x + 200.0
            flash_pkt = CombatInputPacket(InputOp.CAST_POINT, 0, 2, 4, flash_target_x, hero.y, 0, unit_mask=1)
            self.assertTrue(cmd_exec._on_l2_sync_packet(raw_handle_p0, encode_combat_packet_b64(flash_pkt)))
            kernel.run_ticks(12)

            q_releases = [rec for rec in kernel.skill_release_log if rec[2] == "q_slam"]
            self.assertEqual(len(q_releases), 1, "Q-Flash via 0x100001 handle did not release")
            self.assertGreater(q_releases[0][3], flash_target_x - 10.0, "CASTER_LOCAL Q-Flash origin did not shift")

        # 场景 B：仅依赖注入的 player_slot_resolver（不碰任何 jass/cj）同样可解析 0x100001
        sim2 = HeadlessSimAdapter()
        kernel2 = L2CombatKernel(sim2, seed=0x100002, player_slot_resolver=_fake_get_player_id)
        hero2 = kernel2.spawn_unit(owner_slot=0, team_id=0, x=0.0, y=0.0, unit_type="hero", base_move_speed=300.0)
        move_pkt2 = CombatInputPacket(InputOp.MOVE, 0, 0, 5, 180.0, 0.0, 0, unit_mask=1)
        kernel2._on_sync_packet(raw_handle_p0, encode_combat_packet_b64(move_pkt2))
        kernel2.run_ticks(15)
        self.assertGreater(hero2.x, 30.0)


if __name__ == "__main__":
    unittest.main()
