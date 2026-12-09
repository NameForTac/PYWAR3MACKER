"""魔兽争霸3 (1.27a) 已有地图尺寸扩充 / 裁剪与镜头范围同步引擎。

支持在界面中直接对已有 Lni 地图执行四边独立扩充或裁剪：
- 同步重构 `map/war3map.w3e`（无损保留原有地形高度、纹理、悬崖、水面、坡道、边界，并自然延展新增边缘）
- 同步重构 `map/war3map.wpm`（无损迁移自定义 32×32 手刷通行覆盖位并重算全图通行）
- 同步重构 `map/war3map.shd`（无损迁移原有 4×4 阴影图）
- 同步更新 `map/war3map.w3i`、`table/w3i.ini`、`map/war3map.j` 中的可玩宽高与 `SetCameraBounds`
- 通过平移 `w3e.center_x / center_y` 保持原有世界坐标绝对不变，已摆放单位/装饰物/出生点/触发器坐标无需偏移
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

from .terrain_editor.store import W3eMap, load_w3e, save_w3e
from .w3i_binary import create_blank_w3i, load_w3i, save_w3i

MIN_MAP_SIZE = 32
MAX_MAP_SIZE = 480
SIZE_STEP = 32
STANDARD_MAP_SIZES = (32, 64, 96, 128, 160, 192, 224, 256, 320, 384, 480)


@dataclass
class MapSizeInfo:
    width: int
    height: int
    center_x: float
    center_y: float
    playable_width: int
    playable_height: int
    camera_complements: Tuple[int, int, int, int]
    camera_bounds: Tuple[float, ...]
    has_w3e: bool = True
    has_w3i: bool = True


def compute_camera_bounds(
    center_x: float,
    center_y: float,
    width: int,
    height: int,
    complements: Tuple[int, int, int, int] = (6, 6, 4, 8),
) -> Tuple[Tuple[float, ...], Tuple[int, int, int, int], int, int]:
    """根据左下角世界原点、地图总格数与四边边距，计算标准 8 浮点镜头范围与可玩尺寸。"""
    cl = max(0, int(complements[0]))
    cr = max(0, int(complements[1]))
    cb = max(0, int(complements[2]))
    ct = max(0, int(complements[3]))

    # 保证可玩区域至少 16x16 格
    max_h_margin = max(0, width - 16)
    if cl + cr > max_h_margin:
        scale = max_h_margin / float(cl + cr) if (cl + cr) > 0 else 0.0
        cl = int(cl * scale)
        cr = max_h_margin - cl

    max_v_margin = max(0, height - 16)
    if cb + ct > max_v_margin:
        scale = max_v_margin / float(cb + ct) if (cb + ct) > 0 else 0.0
        cb = int(cb * scale)
        ct = max_v_margin - cb

    pw = max(16, width - cl - cr)
    ph = max(16, height - cb - ct)

    min_x = center_x + cl * 128.0
    max_x = center_x + (width - cr) * 128.0
    min_y = center_y + cb * 128.0
    max_y = center_y + (height - ct) * 128.0

    bounds = (min_x, min_y, max_x, max_y, min_x, max_y, max_x, min_y)
    return bounds, (cl, cr, cb, ct), pw, ph


def read_map_size_info(lni_dir: Path) -> Optional[MapSizeInfo]:
    """读取当前 Lni 地图的地形尺寸、世界原点与镜头范围信息。"""
    map_dir = lni_dir / "map"
    w3e_path = map_dir / "war3map.w3e"
    w3i_path = map_dir / "war3map.w3i"
    if not w3e_path.is_file():
        return None

    w3e = load_w3e(w3e_path)
    width = max(1, w3e.grid_w - 1)
    height = max(1, w3e.grid_h - 1)

    has_w3i = w3i_path.is_file()
    if has_w3i:
        w3i = load_w3i(w3i_path)
        comp = tuple(int(x) for x in w3i.camera_complements[:4])
        if len(comp) != 4:
            comp = (6, 6, 4, 8)
        bounds = tuple(float(x) for x in w3i.camera_bounds[:8])
        pw = int(w3i.playable_width)
        ph = int(w3i.playable_height)
    else:
        bounds, comp, pw, ph = compute_camera_bounds(w3e.center_x, w3e.center_y, width, height, (6, 6, 4, 8))

    return MapSizeInfo(
        width=width,
        height=height,
        center_x=float(w3e.center_x),
        center_y=float(w3e.center_y),
        playable_width=pw,
        playable_height=ph,
        camera_complements=(comp[0], comp[1], comp[2], comp[3]),
        camera_bounds=bounds,
        has_w3e=True,
        has_w3i=has_w3i,
    )


def _resize_w3e_grid(w3e: W3eMap, add_left: int, add_right: int, add_bottom: int, add_top: int) -> W3eMap:
    """按四边格数增量重构 W3eMap（正数扩充，负数裁剪），保持原图世界坐标不变。"""
    old_gw, old_gh = w3e.grid_w, w3e.grid_h
    old_w, old_h = old_gw - 1, old_gh - 1
    new_w = old_w + add_left + add_right
    new_h = old_h + add_bottom + add_top
    new_gw = new_w + 1
    new_gh = new_h + 1

    new_cx = float(w3e.center_x) - float(add_left) * 128.0
    new_cy = float(w3e.center_y) - float(add_bottom) * 128.0

    total = new_gw * new_gh
    gh_arr = [0x2000] * total
    wr_arr = [0x2000] * total
    ft_arr = [0x04] * total
    dt_arr = [0] * total
    cl_arr = [0xF2] * total

    old_gh_arr = w3e.ground_heights
    old_wr_arr = w3e.water_raws
    old_ft_arr = w3e.flags_and_texs
    old_dt_arr = w3e.details
    old_cl_arr = w3e.cliff_and_layers

    for ny in range(new_gh):
        oy = ny - add_bottom
        row_dst = ny * new_gw
        if 0 <= oy < old_gh:
            row_src = oy * old_gw
            for nx in range(new_gw):
                ox = nx - add_left
                dst_i = row_dst + nx
                if 0 <= ox < old_gw:
                    src_i = row_src + ox
                    gh_arr[dst_i] = old_gh_arr[src_i]
                    wr_arr[dst_i] = old_wr_arr[src_i]
                    ft_arr[dst_i] = old_ft_arr[src_i]
                    dt_arr[dst_i] = old_dt_arr[src_i]
                    cl_arr[dst_i] = old_cl_arr[src_i]
                else:
                    # 水平扩充边缘：延续最近边界点的高度、层高与地表贴图，清除悬崖/水面/边界/坡道标记
                    c_ox = 0 if ox < 0 else old_gw - 1
                    src_i = row_src + c_ox
                    gh_arr[dst_i] = old_gh_arr[src_i]
                    wr_arr[dst_i] = 0x2000
                    ft_arr[dst_i] = old_ft_arr[src_i] & 0x0F
                    dt_arr[dst_i] = (random.randint(0, 2) << 5) | random.randint(0, 15)
                    cl_arr[dst_i] = 0xF0 | (old_cl_arr[src_i] & 0x0F)
        else:
            c_oy = 0 if oy < 0 else old_gh - 1
            row_src = c_oy * old_gw
            for nx in range(new_gw):
                ox = nx - add_left
                c_ox = 0 if ox < 0 else (old_gw - 1 if ox >= old_gw else ox)
                src_i = row_src + c_ox
                dst_i = row_dst + nx
                gh_arr[dst_i] = old_gh_arr[src_i]
                wr_arr[dst_i] = 0x2000
                ft_arr[dst_i] = old_ft_arr[src_i] & 0x0F
                dt_arr[dst_i] = (random.randint(0, 2) << 5) | random.randint(0, 15)
                cl_arr[dst_i] = 0xF0 | (old_cl_arr[src_i] & 0x0F)

    # 同步迁移 32x32 手刷 WPM 通行覆盖位
    new_wpm_ov: Optional[bytearray] = None
    if w3e.wpm_override is not None and len(w3e.wpm_override) == w3e.wpm_w * w3e.wpm_h:
        old_pw, old_ph = w3e.wpm_w, w3e.wpm_h
        new_pw, new_ph = new_w * 4, new_h * 4
        dx_p = add_left * 4
        dy_p = add_bottom * 4
        ov_dst = bytearray(b"\xff" * (new_pw * new_ph))
        ov_src = w3e.wpm_override

        src_y0 = max(0, -dy_p)
        src_y1 = min(old_ph, new_ph - dy_p)
        src_x0 = max(0, -dx_p)
        src_x1 = min(old_pw, new_pw - dx_p)
        if src_x0 < src_x1 and src_y0 < src_y1:
            copy_w = src_x1 - src_x0
            for sy in range(src_y0, src_y1):
                dy = sy + dy_p
                s_off = sy * old_pw + src_x0
                d_off = dy * new_pw + (src_x0 + dx_p)
                ov_dst[d_off : d_off + copy_w] = ov_src[s_off : s_off + copy_w]
        new_wpm_ov = ov_dst

    return W3eMap(
        version=w3e.version,
        tileset=w3e.tileset,
        custom_tileset=w3e.custom_tileset,
        ground_tiles=list(w3e.ground_tiles),
        cliff_tiles=list(w3e.cliff_tiles),
        grid_w=new_gw,
        grid_h=new_gh,
        center_x=new_cx,
        center_y=new_cy,
        ground_heights=gh_arr,
        water_raws=wr_arr,
        flags_and_texs=ft_arr,
        details=dt_arr,
        cliff_and_layers=cl_arr,
        wpm_override=new_wpm_ov,
    )


def _resize_shd_file(
    shd_path: Path,
    old_w: int,
    old_h: int,
    new_w: int,
    new_h: int,
    add_left: int,
    add_bottom: int,
) -> None:
    """按 4×4 阴影微格偏移重构 war3map.shd，保留旧图阴影。"""
    old_pw, old_ph = old_w * 4, old_h * 4
    new_pw, new_ph = new_w * 4, new_h * 4
    out = bytearray(new_pw * new_ph)

    if shd_path.is_file():
        raw = shd_path.read_bytes()
        if len(raw) >= old_pw * old_ph:
            dx_p = add_left * 4
            dy_p = add_bottom * 4
            src_y0 = max(0, -dy_p)
            src_y1 = min(old_ph, new_ph - dy_p)
            src_x0 = max(0, -dx_p)
            src_x1 = min(old_pw, new_pw - dx_p)
            if src_x0 < src_x1 and src_y0 < src_y1:
                copy_w = src_x1 - src_x0
                for sy in range(src_y0, src_y1):
                    dy = sy + dy_p
                    s_off = sy * old_pw + src_x0
                    d_off = dy * new_pw + (src_x0 + dx_p)
                    out[d_off : d_off + copy_w] = raw[s_off : s_off + copy_w]

    shd_path.write_bytes(bytes(out))


def _update_war3map_j_camera_bounds(j_path: Path, bounds: Tuple[float, ...]) -> bool:
    """同步更新 map/war3map.j 中的 SetCameraBounds(...) 调用。"""
    if not j_path.is_file():
        return False
    text = j_path.read_text(encoding="utf-8", errors="ignore")
    args = ", ".join(f"{v:.1f}" for v in bounds[:8])
    replacement = f"call SetCameraBounds({args})"
    new_text, count = re.subn(r"call\s+SetCameraBounds\s*\([^)]*\)", replacement, text, count=1)
    if count > 0 and new_text != text:
        j_path.write_text(new_text, encoding="utf-8")
        return True
    return False


def _update_w3i_ini_size(
    ini_path: Path,
    width: int,
    height: int,
    bounds: Tuple[float, ...],
    complements: Tuple[int, int, int, int],
) -> bool:
    """若存在兼容用 table/w3i.ini，同步更新地图宽高与镜头范围字段。"""
    if not ini_path.is_file():
        return False
    text = ini_path.read_text(encoding="utf-8", errors="ignore")
    orig = text

    text = re.sub(r"(?m)^(\s*地图宽度\s*=\s*)\d+", rf"\g<1>{width}", text)
    text = re.sub(r"(?m)^(\s*地图长度\s*=\s*)\d+", rf"\g<1>{height}", text)
    comp_str = f"{{{complements[0]}, {complements[1]}, {complements[2]}, {complements[3]}}}"
    text = re.sub(r"(?m)^(\s*镜头范围扩充\s*=\s*)\{[^}]*\}", rf"\g<1>{comp_str}", text)
    bounds_body = ",\n".join(f"{v:.4f}" for v in bounds[:8])
    text = re.sub(
        r"(?ms)^(\s*镜头范围\s*=\s*)\{[^}]*\}",
        rf"\g<1>{{\n{bounds_body}\n}}",
        text,
    )

    if text != orig:
        ini_path.write_text(text, encoding="utf-8")
        return True
    return False


def resize_map_lni(
    lni_dir: Path,
    add_left: int = 0,
    add_right: int = 0,
    add_bottom: int = 0,
    add_top: int = 0,
    *,
    camera_complements: Optional[Tuple[int, int, int, int]] = None,
    regenerate_minimap: bool = True,
) -> Tuple[MapSizeInfo, str]:
    """对已有 Lni 地图执行尺寸扩充 / 裁剪，并同步所有相关二进制与脚本文件。

    参数:
        lni_dir: 地图 Lni 目录（包含 map/war3map.w3e）
        add_left / add_right / add_bottom / add_top: 西/东/南/北四边增减格数（正数扩充，负数裁剪）
        camera_complements: 可选四边不可见边距 (左, 右, 下, 上)，传入 None 则沿用原图设置
        regenerate_minimap: 尺寸变化后是否自动重绘小地图 war3mapMap.blp
    """
    map_dir = lni_dir / "map"
    w3e_path = map_dir / "war3map.w3e"
    if not w3e_path.is_file():
        raise FileNotFoundError(f"未找到地形文件: {w3e_path}（请先解包地图）")

    w3e = load_w3e(w3e_path)
    old_w = w3e.grid_w - 1
    old_h = w3e.grid_h - 1

    new_w = old_w + int(add_left) + int(add_right)
    new_h = old_h + int(add_bottom) + int(add_top)

    if new_w < MIN_MAP_SIZE or new_w > MAX_MAP_SIZE or new_w % SIZE_STEP != 0:
        raise ValueError(f"目标地图宽度 {new_w} 不合法：魔兽3要求为 {MIN_MAP_SIZE}~{MAX_MAP_SIZE} 且为 {SIZE_STEP} 的倍数。")
    if new_h < MIN_MAP_SIZE or new_h > MAX_MAP_SIZE or new_h % SIZE_STEP != 0:
        raise ValueError(f"目标地图高度 {new_h} 不合法：魔兽3要求为 {MIN_MAP_SIZE}~{MAX_MAP_SIZE} 且为 {SIZE_STEP} 的倍数。")

    w3i_path = map_dir / "war3map.w3i"
    if w3i_path.is_file():
        w3i = load_w3i(w3i_path)
    else:
        w3i = create_blank_w3i(lni_dir.name, width=old_w, height=old_h, tileset=w3e.tileset)

    eff_comp = camera_complements if camera_complements is not None else w3i.camera_complements
    if len(eff_comp) != 4:
        eff_comp = (6, 6, 4, 8)

    grid_changed = any((add_left, add_right, add_bottom, add_top))
    if grid_changed:
        new_w3e = _resize_w3e_grid(w3e, int(add_left), int(add_right), int(add_bottom), int(add_top))
        save_w3e(w3e_path, new_w3e, also_update_wpm=True)
        _resize_shd_file(
            map_dir / "war3map.shd",
            old_w,
            old_h,
            new_w,
            new_h,
            int(add_left),
            int(add_bottom),
        )
        new_cx, new_cy = new_w3e.center_x, new_w3e.center_y
    else:
        new_cx, new_cy = w3e.center_x, w3e.center_y

    bounds, eff_comp, pw, ph = compute_camera_bounds(new_cx, new_cy, new_w, new_h, eff_comp)

    w3i.camera_bounds = bounds
    w3i.camera_complements = eff_comp
    w3i.playable_width = pw
    w3i.playable_height = ph
    save_w3i(w3i_path, w3i)

    j_updated = _update_war3map_j_camera_bounds(map_dir / "war3map.j", bounds)
    _update_w3i_ini_size(lni_dir / "table" / "w3i.ini", new_w, new_h, bounds, eff_comp)

    minimap_note = ""
    if regenerate_minimap and grid_changed:
        try:
            from .minimap_gen import ensure_hd_minimap

            ensure_hd_minimap(lni_dir, force=True)
            minimap_note = "，已重绘小地图"
        except Exception:
            minimap_note = ""

    info = MapSizeInfo(
        width=new_w,
        height=new_h,
        center_x=new_cx,
        center_y=new_cy,
        playable_width=pw,
        playable_height=ph,
        camera_complements=eff_comp,
        camera_bounds=bounds,
        has_w3e=True,
        has_w3i=True,
    )

    if grid_changed:
        summary = (
            f"地图尺寸已调整：{old_w}×{old_h} -> {new_w}×{new_h}"
            f"（可玩区 {pw}×{ph}，已同步 w3e/wpm/shd/w3i"
            f"{'/war3map.j' if j_updated else ''}{minimap_note}）"
        )
    else:
        summary = f"镜头范围已更新：{new_w}×{new_h}（可玩区 {pw}×{ph}，已同步 w3i{'/war3map.j' if j_updated else ''}）"
    return info, summary
