"""导出 WC3 v11 地形顶点高度。与项目独立脚本共用相同格式，仅依赖标准库。"""
from __future__ import annotations

import array
import base64
import hashlib
import math
import struct
import sys
import zlib
from functools import lru_cache
from pathlib import Path
from typing import Optional, Tuple


def parse_w3e_bytes(raw: bytes) -> dict:
    """按行读取顶点，heights_q 保存小端有符号四分之一世界单位。"""
    offset = 0

    def read(fmt):
        nonlocal offset
        size = struct.calcsize(fmt)
        if offset + size > len(raw):
            raise ValueError("W3E 文件头或地形纹理表不完整")
        fields = struct.unpack_from(fmt, raw, offset)
        offset += size
        return fields

    magic, version, _tileset, _custom, ground_count = read("<4sIcII")
    if magic != b"W3E!" or version != 11:
        raise ValueError(f"仅支持 W3E! v11，实际为 {magic!r} v{version}")
    offset += 4 * ground_count
    cliff_count, = read("<I")
    offset += 4 * cliff_count
    width, height, origin_x, origin_y = read("<IIff")
    vertex = struct.Struct("<HHBBB")
    count = width * height
    if not count or len(raw) - offset != count * vertex.size:
        raise ValueError(f"W3E 顶点数据与尺寸 {width}x{height} 不符")
    if not math.isfinite(origin_x) or not math.isfinite(origin_y):
        raise ValueError("W3E 原点坐标无效")

    # 始终从原始顶点取邻坡层级，避免高度修正沿斜坡传播。
    def ramp_level(index: int) -> int:
        start = offset + vertex.size * index
        return raw[start + 6] & 0x0F if raw[start + 4] & 0x10 else -1

    heights = array.array("h")
    for i, (ground, _, flags, _, layer) in enumerate(vertex.iter_unpack(memoryview(raw)[offset:])):
        level = layer & 0x0F
        q = (ground - 8192) + (level - 2) * 512
        if flags & 0x10:
            col = i % width
            highest = max(
                level,
                ramp_level(i - 1) if col else -1,
                ramp_level(i + 1) if col + 1 < width else -1,
                ramp_level(i - width) if i >= width else -1,
                ramp_level(i + width) if i + width < count else -1,
            )
            q += 256 * (highest - level)
        heights.append(max(-32768, min(32767, q)))

    if sys.byteorder != "little":
        heights.byteswap()
    return dict(width=width, height=height, origin_x=origin_x, origin_y=origin_y, heights_q=heights)


def render_static_terrain_module(parsed: dict, *, map_name: str, source_sha256: str) -> str:
    payload = base64.b64encode(zlib.compress(parsed["heights_q"].tobytes(), 9)).decode("ascii")
    lines = "\n".join(f'    "{payload[i:i + 96]}"' for i in range(0, len(payload), 96))
    return f'''# 自动生成的静态地形高度表，请勿手动编辑。
import array
import base64
import sys
import zlib
from typing import Tuple

FORMAT_VERSION = 1
MAP_NAME = {map_name!r}
SOURCE_SHA256 = {source_sha256!r}
WIDTH = {parsed["width"]}
HEIGHT = {parsed["height"]}
ORIGIN_X = {parsed["origin_x"]!r}
ORIGIN_Y = {parsed["origin_y"]!r}
STEP = 128.0
SCALE = 0.25
HEIGHTS_ZLIB_B64 = (
{lines}
)
_grid = None


def load_height_grid() -> Tuple[int, int, float, float, float, array.array]:
    global _grid
    if _grid is None:
        values = array.array("h")
        values.frombytes(zlib.decompress(base64.b64decode(HEIGHTS_ZLIB_B64)))
        if len(values) != WIDTH * HEIGHT:
            raise ValueError("静态地形顶点数不匹配")
        if sys.byteorder != "little":
            values.byteswap()
        heights = array.array("f", (q * SCALE for q in values))
        _grid = (WIDTH, HEIGHT, ORIGIN_X, ORIGIN_Y, STEP, heights)
    return _grid
'''


def find_map_w3e(project_root: Path, map_name: Optional[str] = None) -> Tuple[Optional[str], Optional[Path]]:
    """未指定地图时只自动选择唯一的 Lni，避免多图项目误写其他地图的数据。"""
    maps = project_root / "dist" / "maps"
    if map_name:
        path = maps / map_name / "map" / "war3map.w3e"
        return map_name, path if path.is_file() else None
    candidates = [p for p in maps.glob("*/map/war3map.w3e") if p.is_file()]
    if len(candidates) != 1:
        return None, None
    path = candidates[0]
    return path.parent.parent.name, path


@lru_cache(maxsize=1)
def _render_source(raw: bytes, map_name: str) -> str:
    # 连续启动测试时复用上次结果，仍比较完整内容以识别同尺寸改动或输出损坏。
    return render_static_terrain_module(
        parse_w3e_bytes(raw), map_name=map_name, source_sha256=hashlib.sha256(raw).hexdigest()
    )


def export_static_terrain(
    project_root: Path, *, map_name: Optional[str] = None,
    w3e_path: Optional[Path] = None, out_path: Optional[Path] = None,
) -> Tuple[str, Optional[Path], str]:
    if w3e_path is None:
        map_name, w3e_path = find_map_w3e(project_root, map_name)
    if w3e_path is None or not w3e_path.is_file():
        return "missing", None, "未定位到唯一的 war3map.w3e，请指定地图名或 --w3e"
    if not map_name:
        map_name = w3e_path.parent.parent.name if w3e_path.parent.name == "map" else w3e_path.stem
    if out_path is None:
        root = project_root / "src" if (project_root / "src").is_dir() else project_root
        out_path = root / "data" / "static_terrain_height.py"

    source = _render_source(w3e_path.read_bytes(), map_name)
    if out_path.is_file() and out_path.read_text(encoding="utf-8") == source:
        return "skip", out_path, f"静态地形高度表未变化: {out_path}"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(source, encoding="utf-8")
    return "ok", out_path, f"已导出静态地形高度表 [{map_name}]: {out_path}"


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="从 Lni 导出静态地形高度表")
    parser.add_argument("map_name", nargs="?", help="dist/maps 下的地图目录名")
    parser.add_argument("--w3e", type=Path, help="指定源地形文件")
    parser.add_argument("--out", type=Path, help="指定生成的 Python 模块")
    args = parser.parse_args()
    try:
        status, _, summary = export_static_terrain(
            Path(__file__).resolve().parents[1], map_name=args.map_name,
            w3e_path=args.w3e, out_path=args.out,
        )
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"[{status.upper()}] {summary}")
    return 1 if status == "missing" else 0


if __name__ == "__main__":
    raise SystemExit(main())
