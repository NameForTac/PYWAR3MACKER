# -*- coding: utf-8 -*-
"""War3PyStudio 自动高清地形小地图生成模块（w3e + shd -> war3mapMap.blp）。

自动运行规则（无 UI 按钮）：
- 在小助手执行 `lni -> obj/slk` 编译或一键发布前自动触发；
- 若 `assets/war3mapMap.blp`、`lni/map/war3mapMap.blp` 或 `lni/resource/war3mapMap.blp`
  已存在，则直接跳过，完整保留已有小地图；
- 若不存在，则自动解析 `lni/map/war3map.w3e` 与 `lni/map/war3map.shd`，
  生成 512×512 魔兽原生 BLP1 高清地形图写入 `lni/resource/war3mapMap.blp`。
"""
from __future__ import annotations

import io
import math
import struct
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

LogFn = Callable[[str, str], None]

TILE_COLOR_MAP: Dict[str, Tuple[int, int, int]] = {
    "Ldrt": (106, 92, 62),
    "Ldro": (94, 82, 56),
    "Ldrg": (86, 98, 54),
    "Lrok": (112, 110, 102),
    "Lgrs": (58, 104, 42),
    "Lgrd": (42, 82, 34),
    "Fdrt": (112, 88, 58),
    "Fdro": (96, 76, 52),
    "Fdrg": (92, 92, 50),
    "Frok": (108, 102, 94),
    "Fgrs": (98, 102, 46),
    "Fgrd": (74, 82, 38),
    "Wdrt": (108, 102, 92),
    "Wdro": (96, 92, 84),
    "Wsng": (176, 186, 192),
    "Wrok": (114, 118, 122),
    "Wgrs": (82, 104, 72),
    "Wsnw": (208, 218, 224),
    "Adrt": (88, 82, 60),
    "Adrd": (72, 70, 52),
    "Agrs": (46, 92, 48),
    "Arck": (96, 102, 98),
    "Agrd": (34, 72, 42),
    "Avin": (40, 78, 44),
    "Adrg": (64, 84, 52),
    "Alvd": (68, 76, 44),
    "Bdrt": (146, 114, 72),
    "Bdrh": (132, 100, 62),
    "Bdrr": (122, 92, 58),
    "Bdrg": (118, 104, 62),
    "Bdsr": (162, 134, 86),
    "Bdsd": (176, 148, 96),
    "Bflr": (134, 118, 86),
    "Bgrr": (92, 104, 54),
    "Ydrt": (114, 98, 72),
    "Ydtr": (102, 88, 66),
    "Yblm": (124, 120, 112),
    "Ybtl": (138, 134, 124),
    "Ysqd": (128, 124, 116),
    "Yrtl": (132, 126, 114),
    "Ygsb": (66, 108, 48),
    "Yhdg": (44, 84, 38),
    "Ywmb": (148, 144, 134),
    "Vdrt": (112, 94, 64),
    "Vdro": (98, 82, 58),
    "Vcrp": (118, 110, 54),
    "Vcbp": (126, 122, 112),
    "Vstp": (118, 114, 106),
    "Vgrs": (64, 108, 44),
    "Vrck": (108, 106, 98),
    "Vgrt": (50, 88, 38),
    "Idrt": (116, 124, 132),
    "Idtr": (102, 110, 118),
    "Idki": (128, 148, 168),
    "Ibkb": (96, 104, 114),
    "Irbk": (114, 122, 130),
    "Itbk": (132, 140, 148),
    "Iice": (152, 188, 212),
    "Ibsq": (108, 118, 128),
    "Isnw": (210, 222, 232),
    "Ddrt": (76, 68, 62),
    "Dbrk": (94, 88, 82),
    "Drds": (104, 72, 58),
    "Dlvc": (162, 68, 34),
    "Dlav": (196, 86, 30),
    "Ddkr": (68, 64, 62),
    "Dgrs": (58, 78, 48),
    "Dsqd": (92, 88, 84),
    "Zdrt": (116, 104, 76),
    "Zdtr": (102, 92, 68),
    "Zdrg": (82, 104, 62),
    "Zbks": (126, 124, 112),
    "Zsan": (176, 164, 116),
    "Zbkl": (134, 132, 118),
    "Ztil": (118, 126, 114),
    "Zgrs": (56, 108, 58),
    "Zvin": (46, 88, 48),
}

TILESET_FALLBACK_COLOR: Dict[str, Tuple[int, int, int]] = {
    "L": (58, 104, 42),
    "F": (96, 98, 48),
    "W": (190, 202, 210),
    "A": (46, 92, 48),
    "B": (146, 114, 72),
    "Y": (122, 118, 110),
    "V": (64, 108, 44),
    "I": (198, 212, 224),
    "D": (82, 76, 70),
    "Z": (62, 108, 60),
    "O": (124, 78, 54),
}


def _color_for_tile(tile_id: str, main_tileset: str) -> Tuple[int, int, int]:
    if tile_id in TILE_COLOR_MAP:
        return TILE_COLOR_MAP[tile_id]
    low = tile_id.lower()
    if "snw" in low or "ice" in low:
        return (202, 214, 224)
    if "grs" in low or "grd" in low or "vin" in low:
        return (56, 102, 44)
    if "san" in low or "dsr" in low or "dsd" in low:
        return (172, 152, 102)
    if "lav" in low:
        return (188, 76, 32)
    if "rok" in low or "rck" in low or "brk" in low or "til" in low or "sqd" in low:
        return (112, 110, 104)
    if "drt" in low or "dro" in low or "dtr" in low:
        return (108, 92, 64)
    return TILESET_FALLBACK_COLOR.get(main_tileset, (64, 102, 48))


def _parse_w3e(w3e_path: Path) -> Tuple[int, int, str, List[str], List[Tuple[float, float, int, bool, bool, int]]]:
    data = w3e_path.read_bytes()
    if len(data) < 25 or data[:4] != b"W3E!":
        raise ValueError(f"非标准 war3map.w3e 文件: {w3e_path}")
    pos = 8
    main_tileset = chr(data[pos])
    pos += 5
    (ground_cnt,) = struct.unpack_from("<i", data, pos)
    pos += 4
    ground_ids: List[str] = []
    for _ in range(ground_cnt):
        ground_ids.append(data[pos : pos + 4].decode("ascii", errors="replace"))
        pos += 4
    (cliff_cnt,) = struct.unpack_from("<i", data, pos)
    pos += 4 + cliff_cnt * 4
    w, h = struct.unpack_from("<ii", data, pos)
    pos += 16  # w, h, center_x, center_y

    vertices: List[Tuple[float, float, int, bool, bool, int]] = []
    for _ in range(w * h):
        if pos + 7 > len(data):
            break
        raw_gh, raw_wh, flags_tex, _details, cliff_layer = struct.unpack_from("<HHBBB", data, pos)
        pos += 7
        gh = (raw_gh - 0x2000) / 512.0
        wh = ((raw_wh & 0x3FFF) - 0x2000) / 512.0
        tex_idx = flags_tex & 0x0F
        is_blight = bool(flags_tex & 0x20)
        is_water = bool(flags_tex & 0x40)
        layer = cliff_layer & 0x0F
        elev = gh + (layer - 2) * 2.0
        vertices.append((elev, wh, tex_idx, is_blight, is_water, layer))
    return w, h, main_tileset, ground_ids, vertices


def _render_rgb_grid(w3e_path: Path, shd_path: Optional[Path]) -> Tuple[int, int, bytearray]:
    w, h, tileset, ground_ids, verts = _parse_w3e(w3e_path)
    palette = [_color_for_tile(tid, tileset) for tid in ground_ids] or [(58, 104, 42)]

    shd_bytes: Optional[bytes] = None
    shd_w = (w - 1) * 4
    shd_h = (h - 1) * 4
    if shd_path is not None and shd_path.is_file():
        raw_shd = shd_path.read_bytes()
        if len(raw_shd) >= shd_w * shd_h:
            shd_bytes = raw_shd

    rgb = bytearray(w * h * 3)
    lx, ly, lz = -0.58, 0.58, 0.57

    for y in range(h):
        img_row = (h - 1) - y
        row_off = y * w
        for x in range(w):
            elev, wh, tex_idx, is_blight, is_water, layer = verts[row_off + x]
            e_l = verts[row_off + max(0, x - 1)][0]
            e_r = verts[row_off + min(w - 1, x + 1)][0]
            e_d = verts[max(0, y - 1) * w + x][0]
            e_u = verts[min(h - 1, y + 1) * w + x][0]
            dx = (e_r - e_l) * 1.15
            dy = (e_u - e_d) * 1.15
            inv_len = 1.0 / math.sqrt(dx * dx + dy * dy + 1.0)
            nx, ny, nz = -dx * inv_len, -dy * inv_len, inv_len
            shade = max(0.62, min(1.24, 0.72 + 0.48 * (nx * lx + ny * ly + nz * lz)))
            shade *= max(0.84, min(1.18, 1.0 + (layer - 2) * 0.045))

            base_r, base_g, base_b = palette[tex_idx % len(palette)]
            if is_blight:
                base_r, base_g, base_b = (78, 72, 66)

            r = base_r * shade
            g = base_g * shade
            b = base_b * shade

            if is_water and wh > elev - 0.15:
                depth = max(0.0, min(1.0, (wh - elev) / 2.2))
                wr = 26.0 * (1.0 - depth) + 12.0 * depth
                wg = 78.0 * (1.0 - depth) + 36.0 * depth
                wb = 112.0 * (1.0 - depth) + 74.0 * depth
                blend = 0.45 + 0.45 * depth
                r = r * (1.0 - blend) + wr * blend
                g = g * (1.0 - blend) + wg * blend
                b = b * (1.0 - blend) + wb * blend

            if shd_bytes is not None and x < w - 1 and y < h - 1:
                sx = min(shd_w - 1, x * 4 + 2)
                sy = min(shd_h - 1, y * 4 + 2)
                if shd_bytes[sy * shd_w + sx] >= 128:
                    r *= 0.62
                    g *= 0.62
                    b *= 0.62

            o = (img_row * w + x) * 3
            rgb[o] = max(0, min(255, int(r)))
            rgb[o + 1] = max(0, min(255, int(g)))
            rgb[o + 2] = max(0, min(255, int(b)))

    return w, h, rgb


def _encode_blp1_paletted(rgb_img) -> bytes:
    """将 Pillow RGB 图像编码为魔兽 1.27a 100% 原生兼容的 BLP1 256 色调色板格式 (compression=1, alpha=0)。"""
    from PIL import Image

    img = rgb_img.convert("RGB")
    w, h = img.size

    # 用中位切分量化生成全局 256 色调色板（Floyd-Steinberg 抖动保证地形渐变细腻无色带）
    pal_img = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.FLOYDSTEINBERG)
    raw_pal = pal_img.getpalette() or []
    if len(raw_pal) < 768:
        raw_pal = list(raw_pal) + [0] * (768 - len(raw_pal))

    # BLP1 调色板为 256 × 4 字节 BGRA
    palette_bytes = bytearray(1024)
    for i in range(256):
        r = raw_pal[i * 3]
        g = raw_pal[i * 3 + 1]
        b = raw_pal[i * 3 + 2]
        palette_bytes[i * 4] = b
        palette_bytes[i * 4 + 1] = g
        palette_bytes[i * 4 + 2] = r
        palette_bytes[i * 4 + 3] = 255

    # 生成全部 mipmap 级别（同一张 256 色调色板重映射）
    mip_blobs: List[bytes] = []
    cw, ch = w, h
    cur_pal = pal_img
    while True:
        mip_blobs.append(cur_pal.tobytes())
        if (cw == 1 and ch == 1) or len(mip_blobs) >= 16:
            break
        cw = max(1, cw // 2)
        ch = max(1, ch // 2)
        resized = img.resize((cw, ch), Image.Resampling.LANCZOS)
        cur_pal = resized.quantize(palette=pal_img, dither=Image.Dither.NONE)

    # BLP1 头部 156 字节 + 调色板 1024 字节 = 1180 字节起点
    header_and_pal = 156 + 1024
    offsets = [0] * 16
    sizes = [0] * 16
    cursor = header_and_pal
    for i, blob in enumerate(mip_blobs):
        offsets[i] = cursor
        sizes[i] = len(blob)
        cursor += len(blob)

    out = bytearray()
    out += b"BLP1"
    # compression=1 (paletted), flags=0 (0-bit alpha / opaque), w, h, picture_type=5, picture_subtype=1
    out += struct.pack("<IIIIII", 1, 0, w, h, 5, 1)
    out += struct.pack("<16I", *offsets)
    out += struct.pack("<16I", *sizes)
    out += palette_bytes
    for blob in mip_blobs:
        out += blob
    return bytes(out)


def has_existing_minimap_blp(lni_dir: Path, assets_dir: Optional[Path] = None) -> Optional[Path]:
    """若已存在 war3mapMap.blp 则返回其路径，否则返回 None。"""
    candidates = [
        lni_dir / "map" / "war3mapMap.blp",
        lni_dir / "resource" / "war3mapMap.blp",
    ]
    if assets_dir is not None:
        candidates.insert(0, assets_dir / "war3mapMap.blp")
    for p in candidates:
        if p.is_file() and p.stat().st_size > 128:
            return p
    return None


def ensure_hd_minimap(
    lni_dir: Path,
    *,
    assets_dir: Optional[Path] = None,
    size: int = 512,
    force: bool = False,
    on_log: Optional[LogFn] = None,
) -> Optional[Path]:
    """
    自动确保 Lni 地图目录拥有高清 `war3mapMap.blp`：
    - 若已有 `war3mapMap.blp` 且 `force=False`，直接静默跳过并返回现有路径；
    - 若缺失或 `force=True`，则从 `war3map.w3e` + `war3map.shd` 渲染 512×512 高清 BLP1 写入 `resource/war3mapMap.blp`。
    """
    if not force:
        existing = has_existing_minimap_blp(lni_dir, assets_dir)
        if existing is not None:
            return existing

    w3e_path = lni_dir / "map" / "war3map.w3e"
    if not w3e_path.is_file():
        return None

    try:
        from PIL import Image
    except ImportError:
        if on_log:
            on_log("WARN", "未安装 Pillow，跳过自动高清地形小地图生成。")
        return None

    try:
        shd_path = lni_dir / "map" / "war3map.shd"
        gw, gh, rgb = _render_rgb_grid(w3e_path, shd_path if shd_path.is_file() else None)
        img = Image.frombytes("RGB", (gw, gh), bytes(rgb))
        target_size = max(128, int(size))
        hd_img = img.resize((target_size, target_size), Image.Resampling.BICUBIC)
        blp_bytes = _encode_blp1_paletted(hd_img)

        out_path = lni_dir / "resource" / "war3mapMap.blp"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(blp_bytes)
        if on_log:
            on_log("INFO", f"已自动从 war3map.w3e ({gw}x{gh}) 生成高清地形小地图 ({target_size}x{target_size}): war3mapMap.blp")
        return out_path
    except Exception as exc:
        if on_log:
            on_log("WARN", f"自动生成高清地形小地图失败（已跳过）: {exc}")
        return None
