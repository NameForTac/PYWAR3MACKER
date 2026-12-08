"""魔兽争霸3 1.27a (v25) war3map.w3i 完整二进制读写器（零 w2l 依赖，字节级无损往返）。"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple


@dataclass
class W3iPlayer:
    number: int  # 0..11
    controller: int = 1  # 1=用户, 2=电脑, 3=中立, 4=可营救
    race: int = 1  # 0=可选, 1=人族, 2=兽族, 3=不死, 4=暗夜
    fixed_start: int = 0
    name: str = "玩家 1"
    start_x: float = 0.0
    start_y: float = 0.0
    ally_low_priorities: int = 0
    ally_high_priorities: int = 0


@dataclass
class W3iForce:
    flags: int = 0
    player_mask: int = 0xFFFF_FFFF
    name: str = "队伍 1"


@dataclass
class W3iData:
    version: int = 25
    saves: int = 1
    editor_version: int = 6059
    map_name: str = "War3Py Map"
    author: str = "War3Py Studio"
    description: str = ""
    recommended_players: str = "1-4"
    camera_bounds: Tuple[float, ...] = (-3328.0, -3584.0, 3328.0, 3072.0, -3328.0, 3072.0, 3328.0, -3584.0)
    camera_complements: Tuple[int, int, int, int] = (6, 6, 4, 8)
    playable_width: int = 52
    playable_height: int = 52
    flags: int = 0x5810  # masked_areas_partially_visible | water_waves_cliff | water_waves_rolling | expansion
    tileset: bytes = b"L"
    loading_screen_index: int = -1
    loading_screen_model: str = ""
    loading_screen_text: str = ""
    loading_screen_title: str = ""
    loading_screen_subtitle: str = ""
    game_data_set: int = 2
    prologue_path: str = ""
    prologue_text: str = ""
    prologue_title: str = ""
    prologue_subtitle: str = ""
    fog_style: int = 0
    fog_z_start: float = 3000.0
    fog_z_end: float = 5000.0
    fog_density: float = 0.5
    fog_color: Tuple[int, int, int, int] = (0, 0, 0, 255)
    global_weather: bytes = b"\x00\x00\x00\x00"
    sound_env: str = ""
    light_env: bytes = b"\x00"
    water_color: Tuple[int, int, int, int] = (255, 255, 255, 255)
    players: List[W3iPlayer] = field(default_factory=lambda: [W3iPlayer(number=0, name="玩家 1")])
    forces: List[W3iForce] = field(default_factory=lambda: [W3iForce(flags=0, player_mask=1, name="队伍 1")])
    tail_bytes: bytes = b"\x00" * 16  # upgrades(0) + techs(0) + random_units(0) + random_items(0)


def _read_cstr(data: bytes, pos: int) -> Tuple[str, int]:
    end = data.find(b"\x00", pos)
    if end == -1:
        return data[pos:].decode("utf-8", errors="replace"), len(data)
    return data[pos:end].decode("utf-8", errors="replace"), end + 1


def _write_cstr(s: str) -> bytes:
    return s.replace("\x00", "").encode("utf-8") + b"\x00"


def parse_wts_file(wts_path: Optional[Path]) -> Dict[int, str]:
    """解析 war3map.wts 字符串表（用于将 TRIGSTR_xxx 还原为可读文本）。"""
    if wts_path is None or not wts_path.is_file():
        return {}
    text = wts_path.read_text(encoding="utf-8", errors="ignore").lstrip("\ufeff")
    lines = text.splitlines()
    out: Dict[int, str] = {}
    i = 0
    n = len(lines)
    while i < n:
        s = lines[i].strip()
        if s.startswith("STRING "):
            try:
                sid = int(s[7:].strip())
            except ValueError:
                i += 1
                continue
            i += 1
            while i < n and lines[i].strip() != "{":
                i += 1
            if i < n and lines[i].strip() == "{":
                i += 1
                body: List[str] = []
                while i < n and lines[i].strip() != "}":
                    body.append(lines[i])
                    i += 1
                out[sid] = "\n".join(body)
        i += 1
    return out


def resolve_trigstr(value: str, wts: Dict[int, str]) -> str:
    if value.startswith("TRIGSTR_"):
        try:
            sid = int(value[8:].strip())
            if sid in wts:
                return wts[sid]
        except ValueError:
            pass
    return value


def parse_w3i_bytes(data: bytes) -> W3iData:
    """解析 1.27a war3map.w3i (v25) 二进制字节流，完整保留尾部升级/科技/随机表字节。"""
    if len(data) < 40:
        raise ValueError("war3map.w3i 数据过短")
    version, saves, editor_version = struct.unpack_from("<III", data, 0)
    pos = 12
    map_name, pos = _read_cstr(data, pos)
    author, pos = _read_cstr(data, pos)
    description, pos = _read_cstr(data, pos)
    recommended_players, pos = _read_cstr(data, pos)

    cam_bounds = struct.unpack_from("<8f", data, pos)
    pos += 32
    cam_comp = struct.unpack_from("<4i", data, pos)
    pos += 16
    playable_w, playable_h, flags = struct.unpack_from("<iiI", data, pos)
    pos += 12
    tileset = data[pos : pos + 1]
    pos += 1

    loading_index = struct.unpack_from("<i", data, pos)[0]
    pos += 4
    loading_model, pos = _read_cstr(data, pos)
    loading_text, pos = _read_cstr(data, pos)
    loading_title, pos = _read_cstr(data, pos)
    loading_subtitle, pos = _read_cstr(data, pos)

    game_data_set = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    prologue_path, pos = _read_cstr(data, pos)
    prologue_text, pos = _read_cstr(data, pos)
    prologue_title, pos = _read_cstr(data, pos)
    prologue_subtitle, pos = _read_cstr(data, pos)

    fog_style, fog_z_start, fog_z_end, fog_density = struct.unpack_from("<Ifff", data, pos)
    pos += 16
    fog_color = struct.unpack_from("<4B", data, pos)
    pos += 4
    global_weather = data[pos : pos + 4]
    pos += 4
    sound_env, pos = _read_cstr(data, pos)
    light_env = data[pos : pos + 1]
    pos += 1
    water_color = struct.unpack_from("<4B", data, pos)
    pos += 4

    player_count = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    players: List[W3iPlayer] = []
    for _ in range(player_count):
        pnum, ctrl, race, fixed = struct.unpack_from("<IIII", data, pos)
        pos += 16
        pname, pos = _read_cstr(data, pos)
        sx, sy, alow, ahigh = struct.unpack_from("<ffII", data, pos)
        pos += 16
        players.append(
            W3iPlayer(
                number=pnum,
                controller=ctrl,
                race=race,
                fixed_start=fixed,
                name=pname,
                start_x=sx,
                start_y=sy,
                ally_low_priorities=alow,
                ally_high_priorities=ahigh,
            )
        )

    force_count = struct.unpack_from("<I", data, pos)[0]
    pos += 4
    forces: List[W3iForce] = []
    for _ in range(force_count):
        fflags, pmask = struct.unpack_from("<II", data, pos)
        pos += 8
        fname, pos = _read_cstr(data, pos)
        forces.append(W3iForce(flags=fflags, player_mask=pmask, name=fname))

    tail_bytes = data[pos:] if pos <= len(data) else (b"\x00" * 16)
    if len(tail_bytes) < 16:
        tail_bytes = b"\x00" * 16

    return W3iData(
        version=version,
        saves=saves,
        editor_version=editor_version,
        map_name=map_name,
        author=author,
        description=description,
        recommended_players=recommended_players,
        camera_bounds=cam_bounds,
        camera_complements=cam_comp,
        playable_width=playable_w,
        playable_height=playable_h,
        flags=flags,
        tileset=tileset or b"L",
        loading_screen_index=loading_index,
        loading_screen_model=loading_model,
        loading_screen_text=loading_text,
        loading_screen_title=loading_title,
        loading_screen_subtitle=loading_subtitle,
        game_data_set=game_data_set,
        prologue_path=prologue_path,
        prologue_text=prologue_text,
        prologue_title=prologue_title,
        prologue_subtitle=prologue_subtitle,
        fog_style=fog_style,
        fog_z_start=fog_z_start,
        fog_z_end=fog_z_end,
        fog_density=fog_density,
        fog_color=fog_color,
        global_weather=global_weather if len(global_weather) == 4 else b"\x00\x00\x00\x00",
        sound_env=sound_env,
        light_env=light_env if len(light_env) == 1 else b"\x00",
        water_color=water_color,
        players=players,
        forces=forces,
        tail_bytes=tail_bytes,
    )


def dump_w3i_bytes(w3i: W3iData) -> bytes:
    """将 W3iData 序列化为标准 1.27a war3map.w3i (v25) 二进制字节流。"""
    parts: List[bytes] = [
        struct.pack("<III", w3i.version, w3i.saves, w3i.editor_version),
        _write_cstr(w3i.map_name),
        _write_cstr(w3i.author),
        _write_cstr(w3i.description),
        _write_cstr(w3i.recommended_players),
        struct.pack("<8f", *w3i.camera_bounds[:8]),
        struct.pack("<4i", *w3i.camera_complements[:4]),
        struct.pack("<iiI", w3i.playable_width, w3i.playable_height, w3i.flags),
        (w3i.tileset[:1] if w3i.tileset else b"L"),
        struct.pack("<i", w3i.loading_screen_index),
        _write_cstr(w3i.loading_screen_model),
        _write_cstr(w3i.loading_screen_text),
        _write_cstr(w3i.loading_screen_title),
        _write_cstr(w3i.loading_screen_subtitle),
        struct.pack("<I", w3i.game_data_set),
        _write_cstr(w3i.prologue_path),
        _write_cstr(w3i.prologue_text),
        _write_cstr(w3i.prologue_title),
        _write_cstr(w3i.prologue_subtitle),
        struct.pack("<Ifff", w3i.fog_style, w3i.fog_z_start, w3i.fog_z_end, w3i.fog_density),
        struct.pack("<4B", *w3i.fog_color[:4]),
        (w3i.global_weather[:4].ljust(4, b"\x00")),
        _write_cstr(w3i.sound_env),
        (w3i.light_env[:1] if w3i.light_env else b"\x00"),
        struct.pack("<4B", *w3i.water_color[:4]),
        struct.pack("<I", len(w3i.players)),
    ]
    for p in w3i.players:
        parts.append(struct.pack("<IIII", p.number, p.controller, p.race, p.fixed_start))
        parts.append(_write_cstr(p.name))
        parts.append(struct.pack("<ffII", p.start_x, p.start_y, p.ally_low_priorities, p.ally_high_priorities))

    parts.append(struct.pack("<I", len(w3i.forces)))
    for f in w3i.forces:
        parts.append(struct.pack("<II", f.flags, f.player_mask))
        parts.append(_write_cstr(f.name))

    parts.append(w3i.tail_bytes if len(w3i.tail_bytes) >= 16 else (b"\x00" * 16))
    return b"".join(parts)


def load_w3i(path: Path) -> W3iData:
    return parse_w3i_bytes(path.read_bytes())


def save_w3i(path: Path, w3i: W3iData) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump_w3i_bytes(w3i))


def create_blank_w3i(map_name: str, width: int = 64, height: int = 64, tileset: bytes = b"L") -> W3iData:
    """生成全新 1.27a 空白地图的 war3map.w3i 二进制结构（零 w2l 依赖）。"""
    half_w = width * 64.0
    half_h = height * 64.0
    left = -half_w + 6 * 128.0
    right = half_w - 6 * 128.0
    bottom = -half_h + 4 * 128.0
    top = half_h - 8 * 128.0
    pw = max(16, width - 12)
    ph = max(16, height - 12)
    return W3iData(
        version=25,
        saves=1,
        editor_version=6059,
        map_name=map_name,
        author="War3Py Studio",
        description="基于 PY作图小助手 纯代码生成的魔兽争霸3 Python 地图",
        recommended_players="1-4",
        camera_bounds=(left, bottom, right, top, left, top, right, bottom),
        camera_complements=(6, 6, 4, 8),
        playable_width=pw,
        playable_height=ph,
        flags=0x5810,
        tileset=tileset[:1] or b"L",
        players=[W3iPlayer(number=0, controller=1, race=1, fixed_start=0, name="玩家 1", start_x=0.0, start_y=0.0)],
        forces=[W3iForce(flags=0, player_mask=0xFFFF_FFFF, name="队伍 1")],
    )
