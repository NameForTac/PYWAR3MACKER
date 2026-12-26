"""玩家核心对象（m10_player，已完全解耦底层引擎）。"""

from __future__ import annotations

from typing import Any, Optional

from core.m01_backend import get_backend
from core.m01_platform import in_war3, kk_call, mh_call
from core.m03_game_object import GameObject, resolve_handle_id
from core.m04_object_manager import ObjectManager
from utils.id_tools import ID2I

_PS_GOLD = 1
_PS_LUMBER = 2


class Player(GameObject):
    """玩家对象（0~15 号槽位全局唯一）。"""

    _by_id: dict[int, "Player"] = {}
    _refs: Optional[tuple[Any, ...]] = None
    _handle_to_id: dict[int, int] = {}

    @classmethod
    def _ensure_refs(cls) -> None:
        if cls._refs is not None:
            return
        cls._refs = get_backend().get_player_refs()
        cls._handle_to_id = {resolve_handle_id(ref): i for i, ref in enumerate(cls._refs)}

    @classmethod
    def _resolve_id_and_ref(cls, player_or_id: Any) -> tuple[int, Any]:
        cls._ensure_refs()
        assert cls._refs is not None

        if isinstance(player_or_id, Player):
            return player_or_id.id, player_or_id.game_ref

        if isinstance(player_or_id, bool):
            raise ValueError("player id must not be bool")
        if isinstance(player_or_id, int):
            if 0 <= player_or_id < 16:
                if player_or_id >= len(cls._refs):
                    raise ValueError(f"invalid player id: {player_or_id}")
                return player_or_id, cls._refs[player_or_id]
            if player_or_id in cls._handle_to_id:
                pid = cls._handle_to_id[player_or_id]
                return pid, cls._refs[pid]
            raise ValueError(f"无效玩家参数: {player_or_id}（仅支持 0-15 或合法玩家句柄）")

        hid = resolve_handle_id(player_or_id)
        if hid in cls._handle_to_id:
            pid = cls._handle_to_id[hid]
            return pid, cls._refs[pid]
        raise ValueError(f"无效玩家引用: {player_or_id!r}")

    def __new__(cls, player_or_id: Any):
        pid, _ = cls._resolve_id_and_ref(player_or_id)
        inst = cls._by_id.get(pid)
        if inst is None:
            inst = super().__new__(cls)
            cls._by_id[pid] = inst
        return inst

    def __init__(self, player_or_id: Any) -> None:
        if getattr(self, "_initialized", False):
            return
        pid, player_ref = self._resolve_id_and_ref(player_or_id)
        super().__init__(player_ref)
        self.id: int = pid
        self.origin_name: str = get_backend().get_player_name(player_ref)
        ObjectManager.register(self)
        self._initialized = True

    @classmethod
    def get(cls, player_id: int) -> "Player":
        return cls(player_id)

    @classmethod
    def from_ref(cls, player_ref: Any) -> "Player":
        return cls(player_ref)

    @classmethod
    def local(cls) -> "Player":
        """获取本地玩家对象（仅用于本地表现，严禁参与同步逻辑分支）。"""
        return cls(get_backend().get_local_player_ref())

    @classmethod
    def all_players(cls, count: int = 12) -> list["Player"]:
        return [cls(i) for i in range(max(0, min(16, count)))]

    @classmethod
    def reset_for_test(cls) -> None:
        global _CHAT_LOG_TRIGGER, _MESSAGE_LOG_VER
        cls._by_id.clear()
        cls._refs = None
        cls._handle_to_id.clear()
        _MESSAGE_LOG.clear()
        _MESSAGE_LOG_VER = 0
        _CHAT_LOG_TRIGGER = None

    def is_local(self) -> bool:
        return resolve_handle_id(get_backend().get_local_player_ref()) == self.handle_id

    def get_name(self) -> str:
        return get_backend().get_player_name(self.game_ref)

    def set_name(self, name: str) -> None:
        self.origin_name = name
        get_backend().set_player_name(self.game_ref, name)

    @property
    def gold(self) -> int:
        return get_backend().get_player_state(self.game_ref, _PS_GOLD)

    @gold.setter
    def gold(self, value: int) -> None:
        get_backend().set_player_state(self.game_ref, _PS_GOLD, value)

    def add_gold(self, delta: int) -> int:
        new_val = max(0, self.gold + int(delta))
        self.gold = new_val
        return new_val

    @property
    def lumber(self) -> int:
        return get_backend().get_player_state(self.game_ref, _PS_LUMBER)

    @lumber.setter
    def lumber(self, value: int) -> None:
        get_backend().set_player_state(self.game_ref, _PS_LUMBER, value)

    def add_lumber(self, delta: int) -> int:
        new_val = max(0, self.lumber + int(delta))
        self.lumber = new_val
        return new_val

    def is_user(self) -> bool:
        return get_backend().is_player_user(self.game_ref)

    def is_playing(self) -> bool:
        return get_backend().is_player_playing(self.game_ref)

    def is_ally(self, other: "Player | int") -> bool:
        return get_backend().is_player_ally(self.game_ref, Player(other).game_ref)

    def is_enemy(self, other: "Player | int") -> bool:
        return get_backend().is_player_enemy(self.game_ref, Player(other).game_ref)

    def get_tech_level(self, tech_id: int | str) -> int:
        tid = ID2I(tech_id) if isinstance(tech_id, str) else int(tech_id)
        return get_backend().get_player_tech(self.game_ref, tid)

    def set_tech_level(self, tech_id: int | str, level: int) -> None:
        tid = ID2I(tech_id) if isinstance(tech_id, str) else int(tech_id)
        get_backend().set_player_tech(self.game_ref, tid, int(level))

    def check_available(self, raw_id: int | str) -> bool:
        rid = ID2I(raw_id) if isinstance(raw_id, str) else int(raw_id)
        return bool(mh_call("MHPlayer_CheckAvailable", self.game_ref, rid, default=True))

    def send_message(self, text: str, duration: float = 8.0, x: float = 0.0, y: float = 0.0) -> None:
        get_backend().display_text(self.game_ref, text, duration, x, y)
        try:
            local_id = Player.local().id
            if self.id == local_id:
                record_player_message(str(text))
        except Exception:
            pass

    def send_chat(self, text: str, recipient: int = 0) -> None:
        kk_call("DzPlayerSendChat", self.game_ref, text, int(recipient))

    def __str__(self) -> str:
        return f"Player(id={self.id}, name={self.origin_name})"


# ---------------------------------------------------------------------------
# 本地玩家消息历史记录（供自研 F12 记录面板展示，纯本地只读缓存，零联机异步）
# ---------------------------------------------------------------------------
_MAX_MESSAGE_LOG = 200
_MESSAGE_LOG: list[tuple[int, str, str]] = []
_MESSAGE_LOG_VER: int = 0
_CHAT_LOG_TRIGGER: Any = None


def init_player_message_log() -> None:
    """开局第 0 帧全客户端对称挂载玩家聊天监听（严禁放在条件 UI 分支，杜绝联机 Handle 错位异步）。"""
    global _CHAT_LOG_TRIGGER
    if _CHAT_LOG_TRIGGER is not None or not in_war3():
        return
    try:
        from core.m01_platform import cj as _cj

        if _cj is None:
            return
        trig = _cj.CreateTrigger()
        for pid in range(12):
            _cj.TriggerRegisterPlayerChatEvent(trig, _cj.Player(pid), "", False)

        def _on_chat() -> None:
            try:
                p = _cj.GetTriggerPlayer()
                txt = str(_cj.GetEventPlayerChatString() or "").strip()
                if not txt:
                    return
                pname = str(_cj.GetPlayerName(p) or f"玩家{int(_cj.GetPlayerId(p)) + 1}")
                record_player_message(f"[\u804a\u5929] {pname}\uFF1A{txt}", category="\u804a\u5929")
            except Exception:
                pass

        _cj.TriggerAddAction(trig, _on_chat)
        _CHAT_LOG_TRIGGER = trig
    except Exception:
        _CHAT_LOG_TRIGGER = None


def _classify_message(raw_text: str) -> str:
    if raw_text.startswith("[\u804a\u5929]"):
        return "\u804a\u5929"
    if any(k in raw_text for k in ("\u6CE2", "\u9996\u9886", "Boss", "\u65A9\u6740", "\u6389\u843D", "\u88C5\u5907", "\u57FA\u5730", "\u505C\u602A", "\u9632\u7EBF", "\u79D8\u5883", "\u7EC3\u529F", "\u5929\u8D4B", "\u51FA\u6218")):
        return "\u6218\u51B5"
    return "\u7CFB\u7EDF"


def record_player_message(text: str, *, category: Optional[str] = None) -> None:
    """记录一条本地可见消息至环形历史队列。"""
    global _MESSAGE_LOG_VER
    msg = str(text or "").strip()
    if not msg:
        return
    try:
        from core.m05_timer import clock as _clock_ms

        ts_ms = int(_clock_ms())
    except Exception:
        ts_ms = 0
    cat = str(category) if category else _classify_message(msg)
    _MESSAGE_LOG.append((ts_ms, cat, msg))
    if len(_MESSAGE_LOG) > _MAX_MESSAGE_LOG:
        del _MESSAGE_LOG[: len(_MESSAGE_LOG) - _MAX_MESSAGE_LOG]
    _MESSAGE_LOG_VER += 1


def get_player_message_log() -> tuple[int, list[tuple[int, str, str]]]:
    """返回 `(版本号, 消息列表)`。"""
    return _MESSAGE_LOG_VER, list(_MESSAGE_LOG)


def clear_player_message_log() -> None:
    """清空本地消息历史记录。"""
    global _MESSAGE_LOG_VER
    _MESSAGE_LOG.clear()
    _MESSAGE_LOG_VER += 1
