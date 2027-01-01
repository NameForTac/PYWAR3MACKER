# -*- coding: utf-8 -*-
"""F7 双平台同步通道回归测试（Studio 开放模板 core.m07_sync + core.m25_engine_ports）。"""

from __future__ import annotations

import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

STUDIO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = STUDIO_ROOT / "tools" / "templates" / "project_base"
if str(TEMPLATE_ROOT) not in sys.path:
    sys.path.insert(0, str(TEMPLATE_ROOT))

import core.m05_timer as core_timer  # noqa: E402
import core.m07_sync as m07_sync  # noqa: E402
from core.m01_platform import set_log_sink  # noqa: E402
from core.m02_event import bus  # noqa: E402
from core.m07_sync import (  # noqa: E402
    KK_DZ_MAX_PAYLOAD_BYTES,
    MMR_0X6B_MAX_PAYLOAD_BYTES,
    SYNC_PRIO_HIGH,
    SYNC_PRIO_LOW,
    SYNC_PRIO_NORMAL,
    SyncChannel,
)


def _make_fake_cj(*, human_players: int = 2, with_player_queries: bool = True):
    created_triggers: list[dict] = []

    class _FakeCJ:
        PLAYER_SLOT_STATE_PLAYING = 1
        MAP_CONTROL_USER = 0

        @staticmethod
        def CreateTrigger():
            t = {"actions": [], "destroyed": False}
            created_triggers.append(t)
            return t

        @staticmethod
        def TriggerAddAction(trig, fn):
            trig["actions"].append(fn)

        @staticmethod
        def DestroyTrigger(trig):
            trig["destroyed"] = True

    if with_player_queries:
        _FakeCJ.Player = staticmethod(lambda idx: idx)
        _FakeCJ.GetPlayerSlotState = staticmethod(lambda p: 1 if p < human_players else 0)
        _FakeCJ.GetPlayerController = staticmethod(lambda p: 0 if p < human_players else 1)

    return _FakeCJ, created_triggers


class TestStudioDualPlatformSync(unittest.TestCase):
    def setUp(self) -> None:
        self.logs: list[tuple[str, str]] = []
        set_log_sink(lambda lvl, msg: self.logs.append((lvl, msg)))
        bus.off_all()
        core_timer.reset_for_test()

    def tearDown(self) -> None:
        set_log_sink(None)

    def test_01_template_hygiene_zero_legacy_sync_and_zero_private_paths(self) -> None:
        # 动态收集外层宿主目录与当前登录用户名（不在开放仓单测中硬编码任何私有路径）
        forbidden_dynamic_tokens: list[str] = []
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

        legacy_sync_prefix = "MH" + "SyncEvent_"
        win_user_path_re = re.compile(r"(?i)[A-Za-z]:[/\\]Users[/\\][^/\\\s'\"]+")
        for rel in ("core/m07_sync.py", "core/m25_engine_ports.py"):
            src = (TEMPLATE_ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn(legacy_sync_prefix, src, f"Legacy sync reference leaked in {rel}")
            self.assertIsNone(win_user_path_re.search(src), f"Local user path leaked in {rel}")
            for tok in forbidden_dynamic_tokens:
                self.assertNotIn(tok, src, f"Private workspace token leaked in {rel}")

    def test_02_mmr_0x6b_adapter_priority_routing_and_binary_roundtrip(self) -> None:
        fake_cj, triggers = _make_fake_cj(human_players=4)
        channel = SyncChannel(max_payload_bytes=MMR_0X6B_MAX_PAYLOAD_BYTES)
        mmr_apis = {
            "MMR_SyncSendBytes",
            "MMR_SyncData",
            "MMR_RegisterSyncEvent",
            "MMR_GetSyncKey",
            "MMR_GetSyncData",
            "MMR_GetEventPlayer",
            "MMR_SyncFlush",
        }
        reg_map: dict[str, list[dict]] = {}
        tx_calls: list[tuple[str, str, str, int]] = []
        cur_rx = {"player": 3, "key": "", "data": ""}
        flushed_calls = 0

        def _fake_mh_call(name: str, *args, default=None):
            nonlocal flushed_calls
            if name == "MMR_RegisterSyncEvent":
                trig, key = args
                reg_map.setdefault(key, []).append(trig)
                return True
            if name in ("MMR_SyncSendBytes", "MMR_SyncData"):
                key, raw, prio = args
                tx_calls.append((name, key, raw, prio))
                cur_rx["key"] = key
                cur_rx["data"] = raw
                for trig in reg_map.get(key, ()):
                    for act in trig["actions"]:
                        act()
                return True
            if name == "MMR_GetEventPlayer":
                return cur_rx["player"]
            if name == "MMR_GetSyncKey":
                return cur_rx["key"]
            if name == "MMR_GetSyncData":
                return cur_rx["data"]
            if name == "MMR_SyncFlush":
                flushed_calls += 1
                return 2
            return default

        received: list[tuple] = []
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj
        ), mock.patch.object(
            m07_sync, "has_mh", side_effect=lambda fn: fn in mmr_apis
        ), mock.patch.object(
            m07_sync, "has_kk", return_value=True
        ), mock.patch.object(
            m07_sync, "mh_call", side_effect=_fake_mh_call
        ):
            self.assertEqual(channel.transport_name, "mmr_0x6b")
            channel.on("combat:in", lambda p, d: received.append((p, d)))

            # 高优先级 JSON 与原始含 \x00 二进制包均无损往返
            self.assertTrue(channel.send_high("combat:in", {"cmd": "cast", "slot": 1}))
            raw_12b = b"\x06\x04\x00\x2a\x00\x00\xff\x7f\x00\x00\x01\x00"
            self.assertTrue(channel.send_bytes("combat:in", raw_12b, priority=SYNC_PRIO_HIGH))
            self.assertTrue(channel.send("combat:in", "low_hb", priority=SYNC_PRIO_LOW))

            self.assertEqual(tx_calls[0][0], "MMR_SyncData")
            self.assertEqual(tx_calls[0][3], SYNC_PRIO_HIGH)
            self.assertEqual(tx_calls[1][0], "MMR_SyncSendBytes")
            self.assertEqual(tx_calls[1][3], SYNC_PRIO_HIGH)
            self.assertNotIn("\x00", tx_calls[1][2])
            self.assertEqual(tx_calls[2][3], SYNC_PRIO_LOW)

            self.assertEqual(received[0], (3, {"cmd": "cast", "slot": 1}))
            self.assertEqual(received[1], (3, raw_12b))
            self.assertEqual(received[2], (3, "low_hb"))

            # 65535B 边界放行，65536B 显式拒绝
            self.assertTrue(channel.send("combat:in", "x" * MMR_0X6B_MAX_PAYLOAD_BYTES))
            self.assertFalse(channel.send("combat:in", "x" * (MMR_0X6B_MAX_PAYLOAD_BYTES + 1)))

            self.assertEqual(channel.flush(), 2)
            self.assertEqual(flushed_calls, 1)

            channel.clear()
            self.assertTrue(all(t["destroyed"] for t in triggers))

    def test_03_kk_dz_adapter_prefers_immediate_and_enforces_976b_hard_cap(self) -> None:
        fake_cj, triggers = _make_fake_cj(human_players=2)
        # 故意把通道 max_payload_bytes 设为 65535，验证 KK 976B 硬上限不可绕过
        channel = SyncChannel(max_payload_bytes=65535)
        kk_apis = {
            "DzSyncDataImmediately",
            "DzSyncData",
            "DzTriggerRegisterSyncData",
            "DzGetTriggerSyncData",
            "DzGetTriggerSyncPlayer",
        }
        dz_regs: dict[str, list[dict]] = {}
        kk_tx: list[tuple[str, str, str]] = []
        cur_rx = {"player": 9, "data": ""}

        def _fake_kk_call(name: str, *args, default=None):
            if name == "DzTriggerRegisterSyncData":
                trig, prefix, _srv = args
                dz_regs.setdefault(prefix, []).append(trig)
                return None
            if name in ("DzSyncDataImmediately", "DzSyncData"):
                key, raw = args
                kk_tx.append((name, key, raw))
                cur_rx["data"] = raw
                for trig in dz_regs.get(key, ()):
                    for act in trig["actions"]:
                        act()
                return None
            if name == "DzGetTriggerSyncPlayer":
                return cur_rx["player"]
            if name == "DzGetTriggerSyncData":
                return cur_rx["data"]
            return default

        received: list[tuple] = []
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj
        ), mock.patch.object(
            m07_sync, "has_mh", return_value=False
        ), mock.patch.object(
            m07_sync, "has_kk", side_effect=lambda fn: fn in kk_apis
        ), mock.patch.object(
            m07_sync, "kk_call", side_effect=_fake_kk_call
        ):
            self.assertEqual(channel.transport_name, "kk_dz_immediate")
            channel.on("kk:cmd", lambda p, d: received.append((p, d)))

            # 精确 976B 放行并走 DzSyncDataImmediately
            ok_976 = channel.send("kk:cmd", "A" * KK_DZ_MAX_PAYLOAD_BYTES)
            self.assertTrue(ok_976)
            self.assertEqual(kk_tx[-1][0], "DzSyncDataImmediately")
            self.assertEqual(received[-1], (9, "A" * KK_DZ_MAX_PAYLOAD_BYTES))

            # 977B 明确在发送端拒绝，绝不调用底层且不静默丢包
            before_cnt = len(kk_tx)
            self.assertFalse(channel.send("kk:cmd", "A" * (KK_DZ_MAX_PAYLOAD_BYTES + 1)))
            self.assertEqual(len(kk_tx), before_cnt)

            # 中文多字节 UTF-8：325 字 (975B) 放行，326 字 (978B) 拒绝
            self.assertTrue(channel.send("kk:cmd", "中" * 325))
            self.assertFalse(channel.send("kk:cmd", "中" * 326))

            # 二进制帧含 \x00 正常往返，超大二进制被 976B 硬拦截
            pkt12 = b"\x00\x01\x02\x03\x04\x05\x06\x07\x08\x09\x0a\x0b"
            self.assertTrue(channel.send_bytes("kk:cmd", pkt12, priority=SYNC_PRIO_HIGH))
            self.assertEqual(received[-1], (9, pkt12))
            self.assertFalse(channel.send_bytes("kk:cmd", b"\xab" * 740))

            channel.clear()
            self.assertTrue(all(t["destroyed"] for t in triggers))

    def test_04_kk_dz_fallback_when_immediate_unavailable(self) -> None:
        fake_cj, _ = _make_fake_cj(human_players=2)
        channel = SyncChannel()
        kk_apis = {
            "DzSyncData",
            "DzTriggerRegisterSyncData",
            "DzGetTriggerSyncData",
            "DzGetTriggerSyncPlayer",
        }
        tx_names: list[str] = []

        def _fake_kk_call(name: str, *args, default=None):
            if name == "DzSyncData":
                tx_names.append(name)
                return None
            return None

        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj
        ), mock.patch.object(
            m07_sync, "has_mh", return_value=False
        ), mock.patch.object(
            m07_sync, "has_kk", side_effect=lambda fn: fn in kk_apis
        ), mock.patch.object(
            m07_sync, "kk_call", side_effect=_fake_kk_call
        ):
            self.assertEqual(channel.transport_name, "kk_dz")
            channel.on("k", lambda p, d: None)
            self.assertTrue(channel.send("k", "ok"))
            self.assertEqual(tx_names, ["DzSyncData"])

    def test_05_multiplayer_fail_closed_blocks_offline_loopback(self) -> None:
        fake_cj_2p, _ = _make_fake_cj(human_players=2)
        fake_cj_1p, _ = _make_fake_cj(human_players=1)
        fake_cj_unknown, _ = _make_fake_cj(human_players=1, with_player_queries=False)

        # 1. 多人局无真实后端：即使 allow_singleplayer_loopback=True 也严格 Fail-Closed
        channel = SyncChannel(allow_singleplayer_loopback=True)
        received: list[tuple] = []
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj_2p
        ), mock.patch.object(m07_sync, "has_mh", return_value=False), mock.patch.object(
            m07_sync, "has_kk", return_value=False
        ):
            self.assertEqual(channel.transport_name, "none")
            channel.on("move", lambda p, d: received.append((p, d)))
            self.assertFalse(channel.send("move", {"x": 100}, local_player=1))
            self.assertEqual(received, [])
            self.assertTrue(any(lvl == "ERROR" and "Fail-Closed" in msg for lvl, msg in self.logs))

        # 2. 未知玩家数无真实后端：同样 Fail-Closed
        channel_unk = SyncChannel(allow_singleplayer_loopback=True)
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj_unknown
        ), mock.patch.object(m07_sync, "has_mh", return_value=False), mock.patch.object(
            m07_sync, "has_kk", return_value=False
        ):
            self.assertEqual(channel_unk.transport_name, "none")
            channel_unk.on("move", lambda p, d: received.append((p, d)))
            self.assertFalse(channel_unk.send("move", {"x": 100}, local_player=1))
            self.assertEqual(received, [])

        # 3. 单人局默认 allow_singleplayer_loopback=False：Fail-Closed
        channel_1p_default = SyncChannel()
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj_1p
        ), mock.patch.object(m07_sync, "has_mh", return_value=False), mock.patch.object(
            m07_sync, "has_kk", return_value=False
        ):
            self.assertEqual(channel_1p_default.transport_name, "none")
            channel_1p_default.on("move", lambda p, d: received.append((p, d)))
            self.assertFalse(channel_1p_default.send("move", {"x": 100}, local_player=1))
            self.assertEqual(received, [])

        # 4. 单人局显式 allow_singleplayer_loopback=True：放行回环
        channel_1p_allow = SyncChannel(allow_singleplayer_loopback=True)
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m07_sync, "cj", fake_cj_1p
        ), mock.patch.object(m07_sync, "has_mh", return_value=False), mock.patch.object(
            m07_sync, "has_kk", return_value=False
        ):
            self.assertEqual(channel_1p_allow.transport_name, "offline_loopback")
            channel_1p_allow.on("move", lambda p, d: received.append((p, d)))
            self.assertTrue(channel_1p_allow.send("move", {"x": 100}, local_player=1))
            self.assertEqual(received, [(1, {"x": 100})])

    def test_06_offline_headless_backward_compat_and_rate_limit(self) -> None:
        channel = SyncChannel(rate_limit_window_ms=1000, rate_limit_max_calls=2)
        self.assertEqual(channel.transport_name, "offline_loopback")
        got: list[tuple] = []

        def _cb(p, d):
            got.append((p, d))

        channel.on("ev", _cb)
        self.assertTrue(channel.send("ev", {"a": 1}, local_player=5))
        self.assertTrue(channel.send_bytes("ev", b"\x00\xfe\xff", priority=SYNC_PRIO_NORMAL, local_player=5))
        self.assertFalse(channel.send("ev", {"a": 3}, local_player=5))
        self.assertEqual(got, [(5, {"a": 1}), (5, b"\x00\xfe\xff")])

        channel.reset_rate_limit()
        self.assertTrue(channel.send_high("ev", "ok", local_player=5))
        self.assertEqual(got[-1], (5, "ok"))

        channel.off("ev", _cb)
        self.assertTrue(channel.send("ev", "silent", local_player=5))
        self.assertEqual(len(got), 3)

        channel.reset_for_test()
        self.assertFalse(channel.send("ev", "blocked_after_reset", local_player=5))

    def test_07_jass_player_handle_0x100001_normalized_to_slot_across_adapters(self) -> None:
        from types import SimpleNamespace
        import core.m25_engine_ports as m25
        from core.m07_sync import resolve_sync_player_slot
        from core.m25_engine_ports import (
            CombatInputPacket,
            InputOp,
            War3KkAdapter,
            War3MmrAdapter,
            decode_combat_packet_b64,
            resolve_player_slot,
        )

        handle_map = {0x100001: 0, 0x100002: 1}
        fake_cj, _ = _make_fake_cj(human_players=2)
        fake_cj.GetPlayerId = staticmethod(lambda h: handle_map.get(h, -1))

        # 1. 基础句柄与对象规范化校验
        with mock.patch.object(m07_sync, "cj", fake_cj), mock.patch.object(m25, "cj", fake_cj):
            self.assertEqual(resolve_sync_player_slot(0x100001), 0)
            self.assertEqual(resolve_sync_player_slot(0x100002), 1)
            self.assertEqual(resolve_sync_player_slot(SimpleNamespace(index=2)), 2)
            self.assertEqual(resolve_sync_player_slot(SimpleNamespace(id=3)), 3)
            self.assertEqual(resolve_sync_player_slot(4), 4)
            self.assertIsNone(resolve_sync_player_slot(0x100099))
            self.assertEqual(resolve_player_slot(0x100001), 0)
            self.assertEqual(resolve_player_slot(0x100002), 1)
            self.assertEqual(resolve_player_slot(0x100099), -1)

        # 2. War3MmrAdapter: MMR_GetEventPlayer() 返回 0x100001 -> 订阅者收到标准槽位 0
        mmr_apis = {
            "MMR_SyncSendBytes",
            "MMR_SyncData",
            "MMR_RegisterSyncEvent",
            "MMR_GetSyncKey",
            "MMR_GetSyncData",
            "MMR_GetEventPlayer",
        }
        mmr_regs: dict[str, list[dict]] = {}
        cur_mmr = {"player": 0x100001, "key": "", "data": ""}

        def _fake_mh_call(name: str, *args, default=None):
            if name == "MMR_RegisterSyncEvent":
                mmr_regs.setdefault(args[1], []).append(args[0])
                return True
            if name in ("MMR_SyncSendBytes", "MMR_SyncData"):
                cur_mmr["key"], cur_mmr["data"] = args[0], args[1]
                for trig in mmr_regs.get(args[0], ()):
                    for act in trig["actions"]:
                        act()
                return True
            if name == "MMR_GetEventPlayer":
                return cur_mmr["player"]
            if name == "MMR_GetSyncKey":
                return cur_mmr["key"]
            if name == "MMR_GetSyncData":
                return cur_mmr["data"]
            return default

        mmr_rx: list[tuple[int, CombatInputPacket]] = []
        mmr_ch = SyncChannel()
        mmr_adapter = War3MmrAdapter(sync_channel=mmr_ch)
        pkt_q = CombatInputPacket(InputOp.CAST_POINT, 0, 0, 7, 318.0, 127.0)
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m25, "in_war3", return_value=True
        ), mock.patch.object(m07_sync, "cj", fake_cj), mock.patch.object(
            m25, "cj", fake_cj
        ), mock.patch.object(
            m07_sync, "has_mh", side_effect=lambda fn: fn in mmr_apis
        ), mock.patch.object(
            m07_sync, "has_kk", return_value=False
        ), mock.patch.object(
            m07_sync, "mh_call", side_effect=_fake_mh_call
        ):
            mmr_adapter.register("l2:in", lambda slot, raw: mmr_rx.append((slot, decode_combat_packet_b64(raw))))
            self.assertTrue(mmr_adapter.send_packet("l2:in", pkt_q, priority=0))
            cur_mmr["player"] = 0x100099  # 无法解析的伪句柄必须丢弃，绝不传出 1048729
            self.assertTrue(mmr_adapter.send_packet("l2:in", pkt_q, priority=0))

        self.assertEqual(mmr_rx, [(0, pkt_q)])

        # 3. War3KkAdapter: DzGetTriggerSyncPlayer() 返回 0x100002 -> 订阅者收到标准槽位 1
        kk_apis = {
            "DzSyncDataImmediately",
            "DzTriggerRegisterSyncData",
            "DzGetTriggerSyncData",
            "DzGetTriggerSyncPlayer",
        }
        kk_regs: dict[str, list[dict]] = {}
        cur_kk = {"player": 0x100002, "data": ""}

        def _fake_kk_call(name: str, *args, default=None):
            if name == "DzTriggerRegisterSyncData":
                kk_regs.setdefault(args[1], []).append(args[0])
                return None
            if name == "DzSyncDataImmediately":
                cur_kk["data"] = args[1]
                for trig in kk_regs.get(args[0], ()):
                    for act in trig["actions"]:
                        act()
                return None
            if name == "DzGetTriggerSyncPlayer":
                return cur_kk["player"]
            if name == "DzGetTriggerSyncData":
                return cur_kk["data"]
            return default

        kk_rx: list[tuple[int, CombatInputPacket]] = []
        kk_ch = SyncChannel()
        kk_adapter = War3KkAdapter(sync_channel=kk_ch)
        with mock.patch.object(m07_sync, "in_war3", return_value=True), mock.patch.object(
            m25, "in_war3", return_value=True
        ), mock.patch.object(m07_sync, "cj", fake_cj), mock.patch.object(
            m25, "cj", fake_cj
        ), mock.patch.object(
            m07_sync, "has_mh", return_value=False
        ), mock.patch.object(
            m07_sync, "has_kk", side_effect=lambda fn: fn in kk_apis
        ), mock.patch.object(
            m07_sync, "kk_call", side_effect=_fake_kk_call
        ):
            kk_adapter.on_packet("l2:in", lambda slot, raw: kk_rx.append((slot, decode_combat_packet_b64(raw))))
            self.assertTrue(kk_adapter.send_packet("l2:in", pkt_q, priority=0))
            cur_kk["player"] = 0x100099
            self.assertTrue(kk_adapter.send_packet("l2:in", pkt_q, priority=0))

        self.assertEqual(kk_rx, [(1, pkt_q)])


if __name__ == "__main__":
    unittest.main()
