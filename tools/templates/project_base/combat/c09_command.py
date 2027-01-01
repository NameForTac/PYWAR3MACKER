# -*- coding: utf-8 -*-
"""
combat/c09_command.py — 纯 Python 同步模拟基础指令执行器（A 攻击 / S 停止 / H 保持原位 / M 移动）

联机零异步保证：
1. 本地按键与瞄准阶段仅读取输入与坐标，绝不直接下发引擎指令；
2. 确认指令后统一经 `core.m07_sync.sync`（通道 `"unit:cmd"`）广播给全客户端；
3. 同步回调内严格校验单位归属（`unit.owner.id == sender.id`）并同时兼容单选与多选单位：
   - `attack` (A)：目标单位存活则 `IssueTargetOrder("attack")`，否则 `IssuePointOrder("attack", tx, ty)`；
   - `move`   (M)：打断当前引导施法，目标单位存活则 `IssueTargetOrder("move")`，否则 `IssuePointOrder("move", tx, ty)`；
   - `stop`   (S)：打断当前纯 Python 施法状态机并 `IssueImmediateOrder("stop")`；
   - `hold`   (H)：打断当前纯 Python 施法状态机并 `IssueImmediateOrder("holdposition")`。
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, List, Optional

from combat.c08_caster import SkillCaster, skill_caster
from core.m01_platform import cj, in_war3, log_error
from core.m02_event import bus
from core.m04_object_manager import ObjectManager
from core.m07_sync import sync

_SYNC_KEY_CMD = "unit:cmd"
_VALID_CMDS = ("attack", "move", "stop", "hold", "smart")


def _resolve_player_slot(
    sender: Any,
    *,
    player_slot_resolver: Optional[Callable[[Any], Optional[int]]] = None,
) -> int:
    """将任意同步 sender（0..15 / Player 对象 / 原生 JASS player 句柄如 0x100001）规范化为 0..15 槽位。"""
    if sender is None or isinstance(sender, bool):
        return -1
    for attr in ("index", "id"):
        val = getattr(sender, attr, None)
        if val is not None and not callable(val) and isinstance(val, int) and not isinstance(val, bool):
            if 0 <= val < 16:
                return int(val)
    if isinstance(sender, int):
        if 0 <= sender < 16:
            return int(sender)
    if callable(player_slot_resolver):
        try:
            resolved = player_slot_resolver(sender)
            if isinstance(resolved, int) and not isinstance(resolved, bool) and 0 <= resolved < 16:
                return int(resolved)
        except Exception:
            pass
    if cj is not None:
        get_pid = getattr(cj, "GetPlayerId", None)
        if callable(get_pid):
            try:
                pid = get_pid(sender)
                if isinstance(pid, int) and not isinstance(pid, bool) and 0 <= pid < 16:
                    return int(pid)
            except Exception:
                pass
    return -1


@dataclass(frozen=True)
class CommandRecord:
    sender_pid: int
    cmd: str
    unit_hids: tuple[int, ...]
    tx: float
    ty: float
    target_hid: int


class CommandExecutor:
    """全单位同步模拟 A/S/H/M 指令执行器。"""

    def __init__(self) -> None:
        self._inited: bool = False
        self.last_commands: List[CommandRecord] = []
        self._l2_kernel: Any = None
        self._player_slot_resolver: Optional[Callable[[Any], Optional[int]]] = None

    def set_player_slot_resolver(self, resolver: Optional[Callable[[Any], Optional[int]]]) -> None:
        """注入可选玩家槽位解析器（测试或自定义桥接）。"""
        self._player_slot_resolver = resolver

    def bind_l2_kernel(self, kernel: Any) -> None:
        """绑定可选 L2 战斗内核，供 `_on_l2_sync_packet` 规范化槽位后转发。"""
        self._l2_kernel = kernel

    def init(self) -> None:
        if self._inited:
            return
        self._inited = True
        sync.on(_SYNC_KEY_CMD, self._on_sync_cmd)

    def reset(self) -> None:
        self._inited = False
        self.last_commands.clear()
        self._l2_kernel = None
        self._player_slot_resolver = None

    def emit_local_command(
        self,
        cmd: str,
        unit_hids: List[int],
        *,
        tx: float = 0.0,
        ty: float = 0.0,
        target_hid: int = 0,
    ) -> None:
        """纯本地入口：将模拟 A/S/H/M 指令经 sync 广播至全客户端同步执行。"""
        c = str(cmd or "").strip().lower()
        if c not in _VALID_CMDS:
            return
        hids = [int(h) for h in unit_hids if int(h) > 0][:12]
        if not hids:
            return
        self.init()
        sync.send(
            _SYNC_KEY_CMD,
            {
                "cmd": c,
                "u": hids,
                "tx": round(float(tx), 1),
                "ty": round(float(ty), 1),
                "th": int(target_hid),
            },
        )

    def _on_sync_cmd(self, player: Any, data: Any) -> None:
        if not isinstance(data, dict):
            return
        cmd = str(data.get("cmd", "")).strip().lower()
        if cmd not in _VALID_CMDS:
            return
        raw_hids = data.get("u")
        if not isinstance(raw_hids, list) or not raw_hids:
            return
        try:
            tx = float(data.get("tx", 0.0))
            ty = float(data.get("ty", 0.0))
            target_hid = int(data.get("th", 0) or 0)
        except (TypeError, ValueError):
            return

        sender_pid = _resolve_player_slot(player, player_slot_resolver=self._player_slot_resolver)
        target_obj = ObjectManager.get(target_hid) if target_hid else None
        target_ref = getattr(target_obj, "game_ref", None) if target_obj is not None and not getattr(target_obj, "is_destroyed", False) else None

        executed_hids: List[int] = []
        for raw_h in raw_hids[:12]:
            try:
                hid = int(raw_h)
            except (TypeError, ValueError):
                continue
            u = ObjectManager.get(hid)
            if u is None or getattr(u, "is_destroyed", False):
                continue
            if callable(getattr(u, "is_alive", None)) and not u.is_alive():
                continue
            owner = getattr(u, "owner", None)
            if not SkillCaster._is_same_player(owner, player):
                # 多人防作弊：拒绝操控非己方单位（兼容 Player 对象与原生 player 句柄）
                continue

            if self._execute_single(u, cmd, tx=tx, ty=ty, target_obj=target_obj, target_ref=target_ref):
                executed_hids.append(hid)

        if executed_hids:
            self.last_commands.append(
                CommandRecord(
                    sender_pid=sender_pid,
                    cmd=cmd,
                    unit_hids=tuple(executed_hids),
                    tx=tx,
                    ty=ty,
                    target_hid=target_hid,
                )
            )
            if len(self.last_commands) > 32:
                self.last_commands.pop(0)

    def _on_l2_sync_packet(self, sender: Any, payload: Any, *, kernel: Any = None) -> bool:
        """L2 同步包入口：将原生 JASS player 句柄（如 0x100001）规范化为 0..15 槽位后再转发至 L2 内核。"""
        slot = _resolve_player_slot(sender, player_slot_resolver=self._player_slot_resolver)
        if slot < 0:
            return False
        target_kernel = kernel if kernel is not None else self._l2_kernel
        if target_kernel is None:
            return False
        from core.m25_engine_ports import decode_sync_packet

        try:
            pkt = decode_sync_packet(payload)
        except Exception:
            return False
        return bool(target_kernel.enqueue_synced_input(slot, pkt))

    @staticmethod
    def _execute_single(
        u: Any, cmd: str, *, tx: float, ty: float, target_obj: Any = None, target_ref: Any = None
    ) -> bool:
        from combat.c12_state import UnitState, unit_can_attack, unit_can_move, unit_has_state

        if unit_has_state(u, UnitState.STUN):
            return False
        if cmd in ("move", "smart") and not unit_can_move(u):
            return False
        if cmd == "attack" and not unit_can_attack(u):
            return False

        # S/H/M/A/右键智能指令会打断挂起的走近拾取，S/H/M/右键同时打断前摇或引导中的纯 Python 技能
        if cmd in ("stop", "hold", "move", "smart", "attack"):
            bus.emit("combat:unit_command", u, cmd)
        if cmd in ("stop", "hold", "move", "smart"):
            skill_caster.interrupt(u)

        gref = getattr(u, "game_ref", None)
        if not in_war3() or cj is None or not gref:
            return True

        try:
            if cmd == "stop":
                cj.IssueImmediateOrder(gref, "stop")
            elif cmd == "hold":
                cj.IssueImmediateOrder(gref, "holdposition")
            elif cmd == "move":
                if target_ref is not None and target_ref != gref:
                    cj.IssueTargetOrder(gref, "move", target_ref)
                else:
                    cj.IssuePointOrder(gref, "move", float(tx), float(ty))
            elif cmd == "attack":
                if target_ref is not None and target_ref != gref:
                    cj.IssueTargetOrder(gref, "attack", target_ref)
                else:
                    cj.IssuePointOrder(gref, "attack", float(tx), float(ty))
            elif cmd == "smart":
                if target_ref is not None and target_ref != gref:
                    is_enemy = False
                    try:
                        u_owner = getattr(u, "owner", None)
                        t_owner = getattr(target_obj, "owner", None)
                        if u_owner is not None and t_owner is not None and callable(getattr(u_owner, "is_enemy", None)):
                            is_enemy = bool(u_owner.is_enemy(t_owner))
                    except Exception:
                        pass
                    cj.IssueTargetOrder(gref, "attack" if is_enemy else "move", target_ref)
                else:
                    cj.IssuePointOrder(gref, "move", float(tx), float(ty))
            return True
        except Exception as exc:
            log_error(f"[CommandExecutor] 执行指令 {cmd} 异常: {exc}")
            return False


# 全局同步基础指令执行器单例
command_executor = CommandExecutor()
