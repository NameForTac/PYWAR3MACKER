"""魔兽3 地形 (war3map.w3e / war3map.wpm) 与单位摆放 (war3mapUnits.doo / war3map.j / placed_units.json) 读写引擎。"""

from __future__ import annotations

import json
import math
import random
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from ..path_sync import resolve_module_root

# 常见地表纹理的四字符 ID -> (中文名, RGB 显示色)
TILE_STYLE_MAP: Dict[str, Tuple[str, Tuple[int, int, int]]] = {
    "Ldrt": ("泥土 (Ldrt)", (142, 114, 78)),
    "Ldro": ("粗糙泥土 (Ldro)", (125, 98, 66)),
    "Ldrg": ("草地泥土 (Ldrg)", (118, 128, 72)),
    "Lrok": ("岩石地面 (Lrok)", (132, 134, 138)),
    "Lgrs": ("草地 (Lgrs)", (88, 146, 72)),
    "Lgrd": ("深色草地 (Lgrd)", (62, 112, 54)),
    "Fdrt": ("秋季泥土 (Fdrt)", (148, 108, 72)),
    "Fgrs": ("秋季草地 (Fgrs)", (132, 138, 62)),
    "Wsnw": ("雪地 (Wsnw)", (216, 224, 232)),
    "Wgrs": ("冬草 (Wgrs)", (138, 158, 142)),
    "Bdrt": ("荒地泥土 (Bdrt)", (166, 132, 86)),
    "Bdsd": ("沙漠 (Bdsd)", (198, 174, 118)),
    "Adrt": ("灰谷泥土 (Adrt)", (112, 98, 86)),
    "Agrs": ("灰谷草地 (Agrs)", (66, 122, 86)),
    "Ybtl": ("城市方砖 (Ybtl)", (152, 152, 158)),
    "Ysqd": ("广场地砖 (Ysqd)", (168, 162, 148)),
    "Ddrt": ("地牢泥土 (Ddrt)", (92, 84, 96)),
    "Dlav": ("熔岩裂隙 (Dlav)", (192, 84, 42)),
}

FALLBACK_TILE_PALETTE: Tuple[Tuple[int, int, int], ...] = (
    (142, 114, 78),
    (125, 98, 66),
    (118, 128, 72),
    (132, 134, 138),
    (88, 146, 72),
    (62, 112, 54),
    (168, 150, 102),
    (112, 128, 148),
)

# 魔兽 16 槽位玩家显示名与颜色
UNIT_OWNER_OPTIONS: Tuple[Tuple[int, str, str], ...] = (
    (0, "玩家 1 (红)", "#FF0303"),
    (1, "玩家 2 (蓝)", "#0042FF"),
    (2, "玩家 3 (青)", "#1CE6B9"),
    (3, "玩家 4 (紫)", "#540081"),
    (4, "玩家 5 (黄)", "#FFFC01"),
    (5, "玩家 6 (橙)", "#FE8A0E"),
    (6, "玩家 7 (绿)", "#20C000"),
    (7, "玩家 8 (粉)", "#E55BB0"),
    (8, "玩家 9 (灰)", "#959697"),
    (9, "玩家 10 (浅蓝)", "#7EBFF1"),
    (10, "玩家 11 (深绿)", "#106246"),
    (11, "玩家 12 (棕)", "#4E2A04"),
    (12, "中立敌对 (12)", "#DC2626"),
    (13, "中立受害 (13)", "#9CA3AF"),
    (14, "中立特殊 (14)", "#A855F7"),
    (15, "中立被动 (15)", "#F59E0B"),
)

OWNER_COLOR_MAP: Dict[int, str] = {pid: col for pid, _lbl, col in UNIT_OWNER_OPTIONS}

# 内置常用原版单位快捷列表（无需等待加载即可选用）
BUILTIN_QUICK_UNITS: Tuple[Tuple[str, str], ...] = (
    ("Hpal", "圣骑士 (英雄)"),
    ("Hamg", "大法师 (英雄)"),
    ("Hmkg", "山丘之王 (英雄)"),
    ("Obla", "剑圣 (英雄)"),
    ("Ofar", "先知 (英雄)"),
    ("Udea", "死亡骑士 (英雄)"),
    ("Edem", "恶魔猎手 (英雄)"),
    ("hfoo", "步兵"),
    ("hrif", "矮人火枪手"),
    ("hkni", "骑士"),
    ("hpea", "农民"),
    ("ogru", "兽族步兵"),
    ("ugho", "食尸鬼"),
    ("earc", "弓箭手"),
    ("ngol", "金矿"),
    ("ngme", "地精商店"),
    ("nfoh", "生命之泉"),
    ("ntav", "酒馆"),
    ("ngna", "豺狼人"),
    ("nogr", "食人魔战士"),
)


def tile_label_and_rgb(code: str, idx: int) -> Tuple[str, Tuple[int, int, int]]:
    if code in TILE_STYLE_MAP:
        return TILE_STYLE_MAP[code]
    return (f"纹理 {code}", FALLBACK_TILE_PALETTE[idx % len(FALLBACK_TILE_PALETTE)])


# ════════════════════════════════════════════════════════════════════════════
# 1. war3map.w3e 地形网格与 war3map.wpm 通行图
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class W3eMap:
    version: int
    tileset: bytes
    custom_tileset: int
    ground_tiles: List[str]
    cliff_tiles: List[str]
    grid_w: int
    grid_h: int
    center_x: float
    center_y: float
    # 平行数组存储每个顶点（长度 = grid_w * grid_h），便于快速笔刷与撤销快照
    ground_heights: List[int]
    water_raws: List[int]
    flags_and_texs: List[int]
    details: List[int]
    cliff_and_layers: List[int]
    # 32×32 原生 war3map.wpm 手刷覆盖表（长度 = (grid_w-1)*4 * (grid_h-1)*4，0xFF 表示跟随地形默认，其余为魔兽原生通行位掩码）
    wpm_override: Optional[bytearray] = None

    @property
    def wpm_w(self) -> int:
        return max(0, (self.grid_w - 1) * 4)

    @property
    def wpm_h(self) -> int:
        return max(0, (self.grid_h - 1) * 4)

    def ensure_wpm_override(self) -> bytearray:
        need = self.wpm_w * self.wpm_h
        if self.wpm_override is None or len(self.wpm_override) != need:
            self.wpm_override = bytearray(b"\xff" * need)
        return self.wpm_override

    def set_wpm_override(self, px: int, py: int, flag: int) -> bool:
        """设置单个 32×32 子格的手刷通行位（flag < 0 或 0xFF 表示恢复为跟随地形默认）。"""
        pw, ph = self.wpm_w, self.wpm_h
        if not (0 <= px < pw and 0 <= py < ph):
            return False
        ov = self.ensure_wpm_override()
        val = 0xFF if flag < 0 else (flag & 0xFF)
        idx = py * pw + px
        if ov[idx] != val:
            ov[idx] = val
            return True
        return False

    def clear_all_wpm_overrides(self) -> None:
        if self.wpm_override is not None:
            self.wpm_override[:] = b"\xff" * len(self.wpm_override)

    def idx(self, gx: int, gy: int) -> int:
        return gy * self.grid_w + gx

    def in_bounds(self, gx: int, gy: int) -> bool:
        return 0 <= gx < self.grid_w and 0 <= gy < self.grid_h

    def grid_to_world(self, gx: float, gy: float) -> Tuple[float, float]:
        return (self.center_x + gx * 128.0, self.center_y + gy * 128.0)

    def world_to_grid(self, wx: float, wy: float) -> Tuple[float, float]:
        return ((wx - self.center_x) / 128.0, (wy - self.center_y) / 128.0)

    def get_tex(self, gx: int, gy: int) -> int:
        return self.flags_and_texs[self.idx(gx, gy)] & 0x0F

    def set_tex(self, gx: int, gy: int, tex_idx: int, variation: Optional[int] = None) -> None:
        i = self.idx(gx, gy)
        self.flags_and_texs[i] = (self.flags_and_texs[i] & 0xF0) | (tex_idx & 0x0F)
        gvar = (random.randint(0, 15) if variation is None else int(variation)) & 0x1F
        self.details[i] = (self.details[i] & 0xE0) | gvar

    def get_layer(self, gx: int, gy: int) -> int:
        return self.cliff_and_layers[self.idx(gx, gy)] & 0x0F

    def set_layer(
        self,
        gx: int,
        gy: int,
        layer: int,
        cliff_tex: Optional[int] = None,
        cliff_var: Optional[int] = None,
    ) -> None:
        i = self.idx(gx, gy)
        lv = max(0, min(14, int(layer)))
        hi = (cliff_tex << 4) if cliff_tex is not None else (self.cliff_and_layers[i] & 0xF0)
        self.cliff_and_layers[i] = hi | lv
        cvar = (random.randint(0, 2) if cliff_var is None else int(cliff_var)) & 0x07
        self.details[i] = (self.details[i] & 0x1F) | (cvar << 5)

    def has_water(self, gx: int, gy: int) -> bool:
        return bool(self.flags_and_texs[self.idx(gx, gy)] & 0x40)

    def has_ramp(self, gx: int, gy: int) -> bool:
        return bool(self.flags_and_texs[self.idx(gx, gy)] & 0x10)

    def set_ramp(self, gx: int, gy: int, enabled: bool) -> None:
        i = self.idx(gx, gy)
        if enabled:
            self.flags_and_texs[i] |= 0x10
        else:
            self.flags_and_texs[i] &= ~0x10

    def get_ramp_footprint(self, cx: int, cy: int) -> Optional[List[Tuple[int, int]]]:
        """对齐暴雪魔兽3 原版 W3E 斜坡规则：返回合法 1 层直边悬崖对应的 2 格深（6 顶点 `L* L* (L+1)*`）斜坡足迹。"""
        if cx < 0 or cy < 0 or cx >= self.grid_w - 1 or cy >= self.grid_h - 1:
            return None
        corners = ((cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1))
        for x, y in corners:
            if self.has_water(x, y):
                return None
        l00 = self.get_layer(cx, cy)
        l10 = self.get_layer(cx + 1, cy)
        l01 = self.get_layer(cx, cy + 1)
        l11 = self.get_layer(cx + 1, cy + 1)
        lmin = min(l00, l10, l01, l11)
        lmax = max(l00, l10, l01, l11)
        if lmax - lmin != 1:
            return None

        # 垂直悬崖边（左 vs 右）：低地侧需向外延伸 1 格平地形成 L* L* (L+1)*
        if l00 == l01 and l10 == l11 and l00 != l10:
            ext_x = (cx - 1) if l00 < l10 else (cx + 2)
            if not (0 <= ext_x < self.grid_w):
                return None
            if (
                self.has_water(ext_x, cy)
                or self.has_water(ext_x, cy + 1)
                or self.get_layer(ext_x, cy) != lmin
                or self.get_layer(ext_x, cy + 1) != lmin
            ):
                return None
            return [(cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1), (ext_x, cy), (ext_x, cy + 1)]

        # 水平悬崖边（下 vs 上）：低地侧需向外延伸 1 格平地形成 L* / L* / (L+1)*
        if l00 == l10 and l01 == l11 and l00 != l01:
            ext_y = (cy - 1) if l00 < l01 else (cy + 2)
            if not (0 <= ext_y < self.grid_h):
                return None
            if (
                self.has_water(cx, ext_y)
                or self.has_water(cx + 1, ext_y)
                or self.get_layer(cx, ext_y) != lmin
                or self.get_layer(cx + 1, ext_y) != lmin
            ):
                return None
            return [(cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1), (cx, ext_y), (cx + 1, ext_y)]

        return None

    def is_valid_ramp_cell(self, cx: int, cy: int) -> bool:
        """判断单元格 (cx, cy) 是否满足魔兽 WE 合法 2 格深斜坡条件。"""
        return self.get_ramp_footprint(cx, cy) is not None

    def try_carve_ramp_cell(self, cx: int, cy: int, cliff_tex: int = 0) -> Tuple[Optional[List[Tuple[int, int]]], str]:
        """尝试在单元格 (cx, cy) 铺设斜坡：若为 1 层圆角/斜角无水悬崖，自动修直 1 个角点再铺设；返回 (footprint, reason)。"""
        if cx < 0 or cy < 0 or cx >= self.grid_w - 1 or cy >= self.grid_h - 1:
            return None, "oob"
        fp = self.get_ramp_footprint(cx, cy)
        if fp is not None:
            return fp, "ok"
        corners = ((cx, cy), (cx + 1, cy), (cx, cy + 1), (cx + 1, cy + 1))
        if any(self.has_water(x, y) for x, y in corners):
            return None, "water"
        ls = [self.get_layer(x, y) for x, y in corners]
        lmin, lmax = min(ls), max(ls)
        if lmax == lmin:
            return None, "flat"
        if lmax - lmin >= 2:
            return None, f"steep:{lmax - lmin}"
        # 1 层非直边悬崖（圆形笔刷产生的单角凸起/凹角）：尝试微调 1 个角点使其成为直边 1 层悬崖
        l00, l10, l01, l11 = ls
        candidates = [
            # (adj_x, adj_y, target_layer)
            (cx, cy, l10) if (l01 == l11 and l00 != l10) else None,
            (cx + 1, cy, l00) if (l01 == l11 and l00 != l10) else None,
            (cx, cy + 1, l11) if (l00 == l10 and l01 != l11) else None,
            (cx + 1, cy + 1, l01) if (l00 == l10 and l01 != l11) else None,
            (cx, cy, l01) if (l10 == l11 and l00 != l01) else None,
            (cx, cy + 1, l00) if (l10 == l11 and l00 != l01) else None,
            (cx + 1, cy, l11) if (l00 == l01 and l10 != l11) else None,
            (cx + 1, cy + 1, l10) if (l00 == l01 and l10 != l11) else None,
        ]
        for cand in candidates:
            if cand is None:
                continue
            ax, ay, tlv = cand
            old_b = self.cliff_and_layers[self.idx(ax, ay)]
            self.set_layer(ax, ay, tlv, cliff_tex=cliff_tex)
            fp2 = self.get_ramp_footprint(cx, cy)
            if fp2 is not None:
                return fp2, "ok"
            self.cliff_and_layers[self.idx(ax, ay)] = old_b
        return None, "narrow"

    def sanitize_ramps(self) -> int:
        """保留所有满足魔兽3 原版 `L* L* (L+1)*` 2 格深规则的合法斜坡顶点，清理孤立/破损 0x10 标记。"""
        ft = self.flags_and_texs
        if not any(b & 0x10 for b in ft):
            return 0
        w, h = self.grid_w, self.grid_h
        keep = [False] * (w * h)
        for cy in range(h - 1):
            row0 = cy * w
            row1 = row0 + w
            for cx in range(w - 1):
                if (ft[row0 + cx] & 0x10) and (ft[row0 + cx + 1] & 0x10) and (ft[row1 + cx] & 0x10) and (ft[row1 + cx + 1] & 0x10):
                    fp = self.get_ramp_footprint(cx, cy)
                    if fp is not None and all(self.has_ramp(rx, ry) for rx, ry in fp):
                        for rx, ry in fp:
                            keep[self.idx(rx, ry)] = True
        cleared = 0
        for i in range(w * h):
            if (ft[i] & 0x10) and not keep[i]:
                ft[i] &= ~0x10
                cleared += 1
        return cleared

    def sanitize_cliffs(self) -> int:
        """对齐魔兽 WE 规则：平滑全图相邻顶点悬崖层差使其 <= 2，彻底杜绝跨 3~4 层导致的悬空桥洞/透底缺口。"""
        w, h = self.grid_w, self.grid_h
        if w < 2 or h < 2:
            return 0
        try:
            import numpy as np
        except Exception:
            np = None  # type: ignore[assignment]
        if np is not None:
            cl = np.asarray(self.cliff_and_layers, dtype=np.uint8).reshape(h, w)
            lv = (cl & 0x0F).astype(np.int16)
            fixed = 0
            for _ in range(8):
                pad = np.pad(lv, 1, mode="edge")
                nb_max = np.maximum.reduce(
                    [
                        pad[:-2, :-2], pad[:-2, 1:-1], pad[:-2, 2:],
                        pad[1:-1, :-2],                 pad[1:-1, 2:],
                        pad[2:, :-2],  pad[2:, 1:-1],  pad[2:, 2:],
                    ]
                )
                need = (nb_max - lv) > 2
                cnt = int(np.count_nonzero(need))
                if cnt == 0:
                    break
                lv = np.where(need, nb_max - 2, lv)
                fixed += cnt
            if fixed > 0:
                new_cl = ((cl & 0xF0) | (lv.astype(np.uint8) & 0x0F)).ravel().tolist()
                self.cliff_and_layers[:] = new_cl
            return fixed

        fixed = 0
        for _ in range(8):
            changed = False
            for gy in range(h):
                for gx in range(w):
                    lv = self.get_layer(gx, gy)
                    for ny in range(max(0, gy - 1), min(h, gy + 2)):
                        for nx in range(max(0, gx - 1), min(w, gx + 2)):
                            if nx == gx and ny == gy:
                                continue
                            nlv = self.get_layer(nx, ny)
                            if lv - nlv > 2:
                                self.set_layer(nx, ny, lv - 2)
                                fixed += 1
                                changed = True
            if not changed:
                break
        return fixed

    def has_blight(self, gx: int, gy: int) -> bool:
        return bool(self.flags_and_texs[self.idx(gx, gy)] & 0x20)

    def set_blight(self, gx: int, gy: int, enabled: bool) -> None:
        i = self.idx(gx, gy)
        if enabled:
            self.flags_and_texs[i] |= 0x20
        else:
            self.flags_and_texs[i] &= ~0x20

    def has_boundary(self, gx: int, gy: int) -> bool:
        return bool(self.flags_and_texs[self.idx(gx, gy)] & 0x80)

    def set_boundary(self, gx: int, gy: int, enabled: bool) -> None:
        i = self.idx(gx, gy)
        if enabled:
            self.flags_and_texs[i] |= 0x80
        else:
            self.flags_and_texs[i] &= ~0x80

    def set_water(self, gx: int, gy: int, mode: str) -> None:
        """mode: 'shallow' | 'deep' | 'clear'（对齐魔兽 WE 标准水位 0x2000，水面位于岸线下方凹槽内）"""
        i = self.idx(gx, gy)
        edge_bit = self.water_raws[i] & 0x4000
        if mode == "clear":
            self.flags_and_texs[i] &= ~0x40
            self.water_raws[i] = edge_bit | 0x2000
            if self.get_layer(gx, gy) < 2:
                self.set_layer(gx, gy, 2)
        elif mode == "shallow":
            self.flags_and_texs[i] |= 0x40
            self.set_layer(gx, gy, 1)
            self.ground_heights[i] = 0x2000
            self.water_raws[i] = edge_bit | 0x2000
        else:  # deep
            self.flags_and_texs[i] |= 0x40
            self.set_layer(gx, gy, 0)
            self.ground_heights[i] = 0x2000
            self.water_raws[i] = edge_bit | 0x2000

    def snapshot(self) -> Tuple[List[int], List[int], List[int], List[int], Optional[bytes]]:
        return (
            list(self.ground_heights),
            list(self.water_raws),
            list(self.flags_and_texs),
            list(self.cliff_and_layers),
            bytes(self.wpm_override) if self.wpm_override is not None else None,
        )

    def restore(self, snap: Tuple) -> None:
        self.ground_heights = list(snap[0])
        self.water_raws = list(snap[1])
        self.flags_and_texs = list(snap[2])
        self.cliff_and_layers = list(snap[3])
        if len(snap) >= 5:
            self.wpm_override = bytearray(snap[4]) if snap[4] is not None else None

    def to_ppm_bytes(self) -> bytes:
        """生成 2D 俯视地形 RGB 图像（PPM P6 格式，供 tk.PhotoImage 毫秒级直出）。"""
        w, h = self.grid_w, self.grid_h
        palette = [tile_label_and_rgb(code, idx)[1] for idx, code in enumerate(self.ground_tiles)]
        if not palette:
            palette = [FALLBACK_TILE_PALETTE[0]]

        pixels = bytearray(w * h * 3)
        # 图像 y=0 在顶部，对应魔兽网格 gy = h - 1
        for img_y in range(h):
            gy = h - 1 - img_y
            row_off = gy * w
            out_row = img_y * w * 3
            for gx in range(w):
                i = row_off + gx
                ft = self.flags_and_texs[i]
                tex_idx = ft & 0x0F
                r, g, b = palette[tex_idx % len(palette)]

                # 地形起伏 + 层高亮度调制
                layer = self.cliff_and_layers[i] & 0x0F
                gh = self.ground_heights[i] - 0x2000
                shade = (layer - 2) * 16 + int(gh / 48)

                # 水面着色
                if ft & 0x40:
                    if layer == 0:
                        r, g, b = 30, 82, 148
                    else:
                        r = int(r * 0.35 + 48 * 0.65)
                        g = int(g * 0.35 + 132 * 0.65)
                        b = int(b * 0.35 + 196 * 0.65)
                else:
                    r = max(0, min(255, r + shade))
                    g = max(0, min(255, g + shade))
                    b = max(0, min(255, b + shade))

                # 悬崖边缘高亮/阴影描边
                if gx + 1 < w and (self.cliff_and_layers[i + 1] & 0x0F) != layer:
                    r, g, b = int(r * 0.55), int(g * 0.55), int(b * 0.55)
                elif gy > 0 and (self.cliff_and_layers[i - w] & 0x0F) != layer:
                    r, g, b = int(r * 0.55), int(g * 0.55), int(b * 0.55)

                p = out_row + gx * 3
                pixels[p] = r
                pixels[p + 1] = g
                pixels[p + 2] = b

        header = f"P6\n{w} {h}\n255\n".encode("ascii")
        return header + bytes(pixels)

    def build_wpm_grid(
        self,
        apply_override: bool = True,
        extra_path_overlay: Optional[bytes | bytearray | object] = None,
        walkable_clear_mask: Optional[bytes | bytearray | object] = None,
    ) -> bytearray:
        """依次合并地形、物件阻挡、桥面通行与手刷覆盖，返回 32×32 子格通行位。"""
        cells_w = self.grid_w - 1
        cells_h = self.grid_h - 1
        pw = cells_w * 4
        ph = cells_h * 4
        extra = _wpm_buffer(extra_path_overlay, pw * ph, "extra_path_overlay")
        clear = _wpm_buffer(walkable_clear_mask, pw * ph, "walkable_clear_mask")
        try:
            import numpy as np
        except Exception:
            np = None  # type: ignore[assignment]
        if np is not None and cells_w > 0 and cells_h > 0:
            cl = (np.asarray(self.cliff_and_layers, dtype=np.uint8) & 0x0F).reshape(self.grid_h, self.grid_w)
            ft = np.asarray(self.flags_and_texs, dtype=np.uint8).reshape(self.grid_h, self.grid_w)
            l00, l10, l01, l11 = cl[:-1, :-1], cl[:-1, 1:], cl[1:, :-1], cl[1:, 1:]
            l_min = np.minimum(np.minimum(l00, l10), np.minimum(l01, l11))
            l_max = np.maximum(np.maximum(l00, l10), np.maximum(l01, l11))
            ft_or = ft[:-1, :-1] | ft[:-1, 1:] | ft[1:, :-1] | ft[1:, 1:]
            has_water = (ft_or & 0x40) != 0
            has_ramp = (ft_or & 0x10) != 0
            has_bound = (ft_or & 0x80) != 0

            flag = np.zeros((cells_h, cells_w), dtype=np.uint8)
            block_mask = has_bound | ((l_max != l_min) & (~has_ramp)) | (has_water & (l_min == 0))
            shallow_mask = (~block_mask) & has_water
            flag[block_mask] = 0x0A
            flag[shallow_mask] = 0x08

            grid = np.repeat(np.repeat(flag, 4, axis=0), 4, axis=1).ravel()
            if extra is not None:
                grid |= np.frombuffer(extra, dtype=np.uint8)
            if clear is not None:
                grid[np.frombuffer(clear, dtype=np.uint8) != 0] &= 0xFD
            if apply_override and self.wpm_override is not None and len(self.wpm_override) == grid.size:
                ov = np.frombuffer(self.wpm_override, dtype=np.uint8)
                grid = np.where(ov != 0xFF, ov, grid)
            return bytearray(grid.tobytes())

        data = bytearray(pw * ph)
        for gy in range(cells_h):
            for gx in range(cells_w):
                i00 = self.idx(gx, gy)
                i10 = self.idx(gx + 1, gy)
                i01 = self.idx(gx, gy + 1)
                i11 = self.idx(gx + 1, gy + 1)

                layers = (
                    self.cliff_and_layers[i00] & 0x0F,
                    self.cliff_and_layers[i10] & 0x0F,
                    self.cliff_and_layers[i01] & 0x0F,
                    self.cliff_and_layers[i11] & 0x0F,
                )
                has_water = any((self.flags_and_texs[k] & 0x40) for k in (i00, i10, i01, i11))
                has_ramp = any((self.flags_and_texs[k] & 0x10) for k in (i00, i10, i01, i11))
                has_bound = any((self.flags_and_texs[k] & 0x80) for k in (i00, i10, i01, i11))

                flag = 0x00
                if has_bound:
                    flag = 0x02 | 0x08
                elif len(set(layers)) > 1 and not has_ramp:
                    # 悬崖落差（非坡道）：不可行走 + 不可建造
                    flag = 0x02 | 0x08
                elif has_water:
                    if min(layers) == 0:
                        flag = 0x02 | 0x08  # 深水
                    else:
                        flag = 0x08         # 浅水：不可建造但可行走

                if flag:
                    base_py = gy * 4
                    base_px = gx * 4
                    for dy in range(4):
                        row_off = (base_py + dy) * pw + base_px
                        data[row_off : row_off + 4] = bytes((flag,)) * 4

        if extra is not None:
            for i, bits in enumerate(extra):
                data[i] |= bits
        if clear is not None:
            for i, enabled in enumerate(clear):
                if enabled:
                    data[i] &= 0xFD
        if apply_override and self.wpm_override is not None and len(self.wpm_override) == len(data):
            ov = self.wpm_override
            for idx_p, v in enumerate(ov):
                if v != 0xFF:
                    data[idx_p] = v
        return data

    def build_wpm_bytes(
        self,
        extra_path_overlay: Optional[bytes | bytearray | object] = None,
        walkable_clear_mask: Optional[bytes | bytearray | object] = None,
    ) -> bytes:
        """生成包含可选物件通行位和手刷覆盖的完整 war3map.wpm (MP3W)。"""
        pw, ph = self.wpm_w, self.wpm_h
        if extra_path_overlay is None and walkable_clear_mask is None:
            data = self.build_wpm_grid(apply_override=True)
        else:
            data = self.build_wpm_grid(
                apply_override=True,
                extra_path_overlay=extra_path_overlay,
                walkable_clear_mask=walkable_clear_mask,
            )
        header = b"MP3W" + struct.pack("<III", 0, pw, ph)
        return header + bytes(data)

    def load_wpm_overrides(self, wpm_path: Path) -> int:
        """从现有 war3map.wpm 无损恢复所有与地形默认不同的自定义 32×32 通行位。"""
        if not wpm_path.is_file():
            return 0
        raw = wpm_path.read_bytes()
        if len(raw) < 16 or raw[:4] != b"MP3W":
            return 0
        _ver, pw, ph = struct.unpack_from("<III", raw, 4)
        if pw != self.wpm_w or ph != self.wpm_h or len(raw) < 16 + pw * ph:
            return 0
        base = self.build_wpm_grid(apply_override=False)
        disk = raw[16 : 16 + pw * ph]
        try:
            import numpy as np
            b_arr = np.frombuffer(base, dtype=np.uint8)
            d_arr = np.frombuffer(disk, dtype=np.uint8)
            diff = d_arr != b_arr
            diff_cnt = int(np.count_nonzero(diff))
            if diff_cnt > 0:
                ov_arr = np.where(diff, d_arr, np.uint8(0xFF)).astype(np.uint8)
                self.wpm_override = bytearray(ov_arr.tobytes())
            else:
                self.wpm_override = None
            return diff_cnt
        except Exception:
            pass
        ov = bytearray(b"\xff" * (pw * ph))
        diff_cnt = 0
        for i in range(pw * ph):
            if disk[i] != base[i]:
                ov[i] = disk[i]
                diff_cnt += 1
        self.wpm_override = ov if diff_cnt > 0 else None
        return diff_cnt


def _wpm_buffer(value: object, size: int, name: str) -> Optional[memoryview]:
    """按南到北的行序读取单字节网格，也支持旋转后的非连续 NumPy 视图。"""
    if value is None:
        return None
    view = memoryview(value)
    if view.itemsize != 1 or view.nbytes != size:
        raise ValueError(f"{name} must contain {size} one-byte cells")
    if not size or not view.c_contiguous:
        return memoryview(view.tobytes())
    return view.cast("B")


def load_w3e(w3e_path: Path) -> W3eMap:
    """解析标准 war3map.w3e (W3E! v11)。"""
    raw = w3e_path.read_bytes()
    if len(raw) < 25 or raw[:4] != b"W3E!":
        raise ValueError(f"无效的 war3map.w3e 文件: {w3e_path}")
    off = 4
    (version,) = struct.unpack_from("<I", raw, off)
    off += 4
    tileset = raw[off : off + 1]
    off += 1
    (custom_tileset,) = struct.unpack_from("<I", raw, off)
    off += 4

    (num_ground,) = struct.unpack_from("<I", raw, off)
    off += 4
    ground_tiles = []
    for _ in range(num_ground):
        ground_tiles.append(raw[off : off + 4].decode("ascii", errors="ignore"))
        off += 4

    (num_cliff,) = struct.unpack_from("<I", raw, off)
    off += 4
    cliff_tiles = []
    for _ in range(num_cliff):
        cliff_tiles.append(raw[off : off + 4].decode("ascii", errors="ignore"))
        off += 4

    grid_w, grid_h, center_x, center_y = struct.unpack_from("<IIff", raw, off)
    off += 16

    total = grid_w * grid_h
    try:
        import numpy as np
    except Exception:
        np = None  # type: ignore[assignment]
    avail_verts = max(0, min(total, (len(raw) - off) // 7))
    if np is not None and avail_verts > 0:
        dt_rec = np.dtype([
            ("gh", "<u2"),
            ("wr", "<u2"),
            ("ft", "u1"),
            ("dt", "u1"),
            ("cl", "u1"),
        ])
        arr = np.frombuffer(raw, dtype=dt_rec, count=avail_verts, offset=off)
        if avail_verts == total:
            ground_heights = arr["gh"].tolist()
            water_raws = arr["wr"].tolist()
            flags_and_texs = arr["ft"].tolist()
            details = arr["dt"].tolist()
            cliff_and_layers = arr["cl"].tolist()
        else:
            pad = total - avail_verts
            ground_heights = arr["gh"].tolist() + [0x2000] * pad
            water_raws = arr["wr"].tolist() + [0x2000] * pad
            flags_and_texs = arr["ft"].tolist() + [0x04] * pad
            details = arr["dt"].tolist() + [0] * pad
            cliff_and_layers = arr["cl"].tolist() + [0xF2] * pad
        off += avail_verts * 7
    else:
        ground_heights = [0x2000] * total
        water_raws = [0x2000] * total
        flags_and_texs = [0x04] * total
        details = [0] * total
        cliff_and_layers = [0xF2] * total
        for i in range(avail_verts):
            gh, wr, ft, dt, cl = struct.unpack_from("<HHBBB", raw, off)
            ground_heights[i] = gh
            water_raws[i] = wr
            flags_and_texs[i] = ft
            details[i] = dt
            cliff_and_layers[i] = cl
            off += 7

    w3e_obj = W3eMap(
        version=version,
        tileset=tileset,
        custom_tileset=custom_tileset,
        ground_tiles=ground_tiles,
        cliff_tiles=cliff_tiles,
        grid_w=grid_w,
        grid_h=grid_h,
        center_x=center_x,
        center_y=center_y,
        ground_heights=ground_heights,
        water_raws=water_raws,
        flags_and_texs=flags_and_texs,
        details=details,
        cliff_and_layers=cliff_and_layers,
    )
    w3e_obj.load_wpm_overrides(w3e_path.parent / "war3map.wpm")
    return w3e_obj


def save_w3e(
    w3e_path: Path,
    w3e: W3eMap,
    also_update_wpm: bool = True,
    extra_path_overlay=None,
    walkable_clear_mask=None,
) -> None:
    """写出 war3map.w3e，并可选自动重算同目录 war3map.wpm 通行寻路图。"""
    w3e.sanitize_cliffs()
    w3e.sanitize_ramps()
    buf = bytearray()
    buf.extend(b"W3E!")
    buf.extend(struct.pack("<I", w3e.version or 11))
    buf.extend((w3e.tileset or b"L")[:1])
    buf.extend(struct.pack("<I", w3e.custom_tileset))
    buf.extend(struct.pack("<I", len(w3e.ground_tiles)))
    for t in w3e.ground_tiles:
        buf.extend(t.encode("ascii", errors="ignore").ljust(4, b"\x00")[:4])
    buf.extend(struct.pack("<I", len(w3e.cliff_tiles)))
    for c in w3e.cliff_tiles:
        buf.extend(c.encode("ascii", errors="ignore").ljust(4, b"\x00")[:4])
    buf.extend(struct.pack("<IIff", w3e.grid_w, w3e.grid_h, w3e.center_x, w3e.center_y))

    total = w3e.grid_w * w3e.grid_h
    try:
        import numpy as np
    except Exception:
        np = None  # type: ignore[assignment]
    if np is not None and total > 0:
        dt_rec = np.dtype([("gh", "<u2"), ("wr", "<u2"), ("ft", "u1"), ("dt", "u1"), ("cl", "u1")])
        rec = np.empty(total, dtype=dt_rec)
        rec["gh"] = np.asarray(w3e.ground_heights[:total], dtype=np.uint16)
        rec["wr"] = np.asarray(w3e.water_raws[:total], dtype=np.uint16)
        rec["ft"] = np.asarray(w3e.flags_and_texs[:total], dtype=np.uint8)
        rec["dt"] = np.asarray(w3e.details[:total], dtype=np.uint8)
        rec["cl"] = np.asarray(w3e.cliff_and_layers[:total], dtype=np.uint8)
        buf.extend(rec.tobytes())
    else:
        for i in range(total):
            buf.extend(
                struct.pack(
                    "<HHBBB",
                    w3e.ground_heights[i] & 0xFFFF,
                    w3e.water_raws[i] & 0xFFFF,
                    w3e.flags_and_texs[i] & 0xFF,
                    w3e.details[i] & 0xFF,
                    w3e.cliff_and_layers[i] & 0xFF,
                )
            )
    # Validate optional overlays before writing either file.
    wpm_data = None
    if also_update_wpm and (extra_path_overlay is not None or walkable_clear_mask is not None):
        wpm_data = w3e.build_wpm_bytes(extra_path_overlay, walkable_clear_mask)
    w3e_path.parent.mkdir(parents=True, exist_ok=True)
    w3e_path.write_bytes(bytes(buf))

    if also_update_wpm:
        wpm_path = w3e_path.parent / "war3map.wpm"
        wpm_path.write_bytes(wpm_data if wpm_data is not None else w3e.build_wpm_bytes())


# ════════════════════════════════════════════════════════════════════════════
# 2. war3mapUnits.doo 单位摆放 + war3map.j CreateAllUnits + placed_units.json
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class PlacedUnit:
    type_id: str
    x: float
    y: float
    z: float = 0.0
    angle_deg: float = 270.0
    scale: float = 1.0
    player: int = 0
    variation: int = 0
    hp: int = -1
    mp: int = -1
    gold: int = 0
    hero_level: int = 1
    creation_id: int = 1
    name_hint: str = ""


def load_units_doo(doo_path: Path) -> List[PlacedUnit]:
    """解析标准 war3mapUnits.doo (W3do v8/sub11)。"""
    if not doo_path.is_file():
        return []
    raw = doo_path.read_bytes()
    if len(raw) < 16 or raw[:4] != b"W3do":
        return []
    off = 4
    version, sub_ver, count = struct.unpack_from("<III", raw, off)
    off += 12

    units: List[PlacedUnit] = []
    for idx in range(count):
        if off + 44 > len(raw):
            break
        type_id = raw[off : off + 4].decode("ascii", errors="ignore")
        off += 4
        (variation,) = struct.unpack_from("<i", raw, off)
        off += 4
        x, y, z = struct.unpack_from("<fff", raw, off)
        off += 12
        (angle_rad,) = struct.unpack_from("<f", raw, off)
        off += 4
        sx, sy, sz = struct.unpack_from("<fff", raw, off)
        off += 12
        off += 1  # flags
        (player,) = struct.unpack_from("<i", raw, off)
        off += 4
        off += 2  # unknown 2 bytes
        hp, mp = struct.unpack_from("<ii", raw, off)
        off += 8

        if version >= 8:
            off += 4  # item_table_ptr
        (item_sets,) = struct.unpack_from("<i", raw, off)
        off += 4
        for _ in range(max(0, item_sets)):
            if off + 4 > len(raw):
                break
            (items_in_set,) = struct.unpack_from("<i", raw, off)
            off += 4
            skip_bytes = max(0, items_in_set) * 8
            if off + skip_bytes > len(raw):
                off = len(raw)
                break
            off += skip_bytes

        (gold,) = struct.unpack_from("<i", raw, off)
        off += 4
        off += 4  # target_acquisition float
        hero_level = 1
        if version >= 8:
            hero_level = struct.unpack_from("<i", raw, off)[0]
            off += 16  # level, str, agi, int
        else:
            hero_level = struct.unpack_from("<i", raw, off)[0]
            off += 4

        (inv_cnt,) = struct.unpack_from("<i", raw, off)
        off += 4
        off += max(0, inv_cnt) * 8

        (abil_cnt,) = struct.unpack_from("<i", raw, off)
        off += 4
        off += max(0, abil_cnt) * 12

        (rand_flag,) = struct.unpack_from("<i", raw, off)
        off += 4
        if rand_flag == 0:
            off += 4
        elif rand_flag == 1:
            off += 8
        elif rand_flag == 2:
            (rcnt,) = struct.unpack_from("<i", raw, off)
            off += 4 + max(0, rcnt) * 8

        off += 8  # custom_color + waygate
        (creation_id,) = struct.unpack_from("<i", raw, off)
        off += 4

        units.append(
            PlacedUnit(
                type_id=type_id,
                x=float(x),
                y=float(y),
                z=float(z),
                angle_deg=round(math.degrees(angle_rad) % 360.0, 2),
                scale=round(float(sx or 1.0), 3),
                player=max(0, min(15, int(player))),
                variation=int(variation),
                hp=int(hp),
                mp=int(mp),
                gold=int(gold),
                hero_level=max(1, int(hero_level)),
                creation_id=int(creation_id) or (idx + 1),
            )
        )
    return units


def save_units_doo(doo_path: Path, units: List[PlacedUnit]) -> None:
    """写出标准 war3mapUnits.doo (W3do v8/sub11)。"""
    buf = bytearray()
    buf.extend(b"W3do")
    buf.extend(struct.pack("<III", 8, 11, len(units)))

    for idx, u in enumerate(units, start=1):
        tid = u.type_id.encode("ascii", errors="ignore").ljust(4, b"\x00")[:4]
        rad = math.radians(u.angle_deg % 360.0)
        sc = float(u.scale or 1.0)
        cid = int(u.creation_id) if u.creation_id > 0 else idx
        gold_val = int(u.gold) if u.gold > 0 else (12500 if u.type_id == "ngol" else 0)

        buf.extend(tid)
        buf.extend(struct.pack("<i", int(u.variation)))
        buf.extend(struct.pack("<fff", float(u.x), float(u.y), float(u.z)))
        buf.extend(struct.pack("<f", rad))
        buf.extend(struct.pack("<fff", sc, sc, sc))
        buf.extend(b"\x00")  # flags
        buf.extend(struct.pack("<i", max(0, min(15, int(u.player)))))
        buf.extend(b"\x00\x00")
        buf.extend(struct.pack("<ii", int(u.hp), int(u.mp)))
        buf.extend(struct.pack("<ii", -1, 0))  # item_table_ptr, item_sets_count
        buf.extend(struct.pack("<if", gold_val, -1.0))
        buf.extend(struct.pack("<iiii", max(1, int(u.hero_level)), 0, 0, 0))
        buf.extend(struct.pack("<ii", 0, 0))  # inv_count, abil_count
        buf.extend(struct.pack("<ii", 0, 0))  # rand_flag=0, rand_level=0
        buf.extend(struct.pack("<iii", -1, -1, cid))

    doo_path.parent.mkdir(parents=True, exist_ok=True)
    doo_path.write_bytes(bytes(buf))


def sync_war3map_j_units(lni_dir: Path, units: List[PlacedUnit]) -> bool:
    """将已摆放单位同步写入 map/war3map.j 的 CreateAllUnits()，确保进图原生刷出。"""
    map_j = lni_dir / "map" / "war3map.j"
    if not map_j.is_file():
        return False

    jtext = map_j.read_text(encoding="utf-8", errors="ignore")
    lines = ["function CreateAllUnits takes nothing returns nothing"]
    valid_units = [u for u in units if u.type_id and u.type_id != "sloc"]
    if valid_units:
        lines.append("    local unit u")
        for u in valid_units:
            tid = u.type_id.replace("'", "")[:4]
            owner = max(0, min(15, int(u.player)))
            lines.append(
                f"    set u = CreateUnit(Player({owner}), '{tid}', {u.x:.1f}, {u.y:.1f}, {u.angle_deg:.2f})"
            )
            if abs(float(u.scale or 1.0) - 1.0) > 0.01:
                sc = float(u.scale)
                lines.append(f"    call SetUnitScale(u, {sc:.2f}, {sc:.2f}, {sc:.2f})")
            if u.type_id == "ngol":
                lines.append(f"    call SetResourceAmount(u, {int(u.gold) if u.gold > 0 else 12500})")
        lines.append("    set u = null")
    lines.append("endfunction")
    func_code = "\n".join(lines)

    pat_func = re.compile(r"function\s+CreateAllUnits\s+takes\s+nothing\s+returns\s+nothing.*?endfunction", re.DOTALL)
    if pat_func.search(jtext):
        jtext = pat_func.sub(lambda _m: func_code, jtext, count=1)
    else:
        pat_main = re.compile(r"(?=function\s+main\s+takes\s+nothing\s+returns\s+nothing)")
        if pat_main.search(jtext):
            jtext = pat_main.sub(func_code + "\n\n", jtext, count=1)

    if "call CreateAllUnits()" not in jtext:
        pat_blizz = re.compile(r"([ \t]*call\s+InitBlizzard\(\)\s*\r?\n)")
        if pat_blizz.search(jtext):
            jtext = pat_blizz.sub(r"\1    call CreateAllUnits()\n", jtext, count=1)

    map_j.write_text(jtext, encoding="utf-8")
    return True


def export_placed_units_json(
    project_dir: Path,
    map_name: str,
    units: List[PlacedUnit],
    unit_name_map: Optional[Dict[str, str]] = None,
) -> Path:
    """同步导出 src/data/placed_units.json（兼容根目录 data/），方便 Python 代码直接读取单位坐标与列表。"""
    mod_root = resolve_module_root(project_dir)
    out_path = mod_root / "data" / "placed_units.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    items = []
    for idx, u in enumerate(units, start=1):
        if not u.type_id or u.type_id == "sloc":
            continue
        uname = u.name_hint or (unit_name_map.get(u.type_id, "") if unit_name_map else "") or u.type_id
        items.append(
            {
                "id": int(u.creation_id) if u.creation_id > 0 else idx,
                "type_id": u.type_id,
                "name": uname,
                "player": int(u.player),
                "x": round(float(u.x), 2),
                "y": round(float(u.y), 2),
                "angle": round(float(u.angle_deg), 2),
                "scale": round(float(u.scale or 1.0), 3),
            }
        )

    payload = {
        "map_name": map_name,
        "count": len(items),
        "units": items,
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


# ════════════════════════════════════════════════════════════════════════════
# 3. war3map.w3r 区域矩形 (WE Regions v5) + src/data/regions.json
# ════════════════════════════════════════════════════════════════════════════
@dataclass
class MapRegion:
    name: str
    left: float
    bottom: float
    right: float
    top: float
    region_id: int = 0
    weather_id: str = ""
    ambient_sound: str = ""
    color_rgb: Tuple[int, int, int] = (128, 128, 255)


def load_w3r(w3r_path: Path) -> List[MapRegion]:
    """解析标准 war3map.w3r (WE v5 区域矩形定义)。"""
    if not w3r_path.is_file():
        return []
    raw = w3r_path.read_bytes()
    if len(raw) < 8:
        return []
    _ver, count = struct.unpack_from("<II", raw, 0)
    off = 8
    regions: List[MapRegion] = []
    for idx in range(count):
        if off + 16 > len(raw):
            break
        left, right, bottom, top = struct.unpack_from("<ffff", raw, off)
        off += 16
        end_name = raw.find(b"\x00", off)
        if end_name < 0:
            break
        name = raw[off:end_name].decode("utf-8", errors="replace")
        off = end_name + 1
        if off + 8 > len(raw):
            break
        (reg_id,) = struct.unpack_from("<I", raw, off)
        off += 4
        weather = raw[off : off + 4].replace(b"\x00", b"").decode("ascii", errors="ignore")
        off += 4
        end_snd = raw.find(b"\x00", off)
        if end_snd < 0:
            break
        sound = raw[off:end_snd].decode("utf-8", errors="replace")
        off = end_snd + 1
        if off + 4 > len(raw):
            break
        b_c, g_c, r_c, _a = struct.unpack_from("<BBBB", raw, off)
        off += 4
        regions.append(
            MapRegion(
                name=name or f"Region_{idx + 1}",
                left=min(left, right),
                bottom=min(bottom, top),
                right=max(left, right),
                top=max(bottom, top),
                region_id=int(reg_id),
                weather_id=weather,
                ambient_sound=sound,
                color_rgb=(r_c, g_c, b_c),
            )
        )
    return regions


def save_w3r(w3r_path: Path, regions: List[MapRegion]) -> None:
    """写出标准 war3map.w3r (WE v5)。"""
    buf = bytearray()
    buf.extend(struct.pack("<II", 5, len(regions)))
    for idx, r in enumerate(regions):
        left, right = min(r.left, r.right), max(r.left, r.right)
        bottom, top = min(r.bottom, r.top), max(r.bottom, r.top)
        buf.extend(struct.pack("<ffff", float(left), float(right), float(bottom), float(top)))
        buf.extend((r.name or f"Region_{idx + 1}").encode("utf-8") + b"\x00")
        buf.extend(struct.pack("<I", int(r.region_id if r.region_id >= 0 else idx)))
        w_bytes = (r.weather_id or "").encode("ascii", errors="ignore")[:4].ljust(4, b"\x00")
        buf.extend(w_bytes)
        buf.extend((r.ambient_sound or "").encode("utf-8") + b"\x00")
        rc, gc, bc = r.color_rgb
        buf.extend(struct.pack("<BBBB", int(bc) & 0xFF, int(gc) & 0xFF, int(rc) & 0xFF, 255))
    w3r_path.parent.mkdir(parents=True, exist_ok=True)
    w3r_path.write_bytes(bytes(buf))


def export_regions_json(project_dir: Path, map_name: str, regions: List[MapRegion]) -> Path:
    """同步导出 src/data/regions.json，方便 Python 触发器直接按名称读取区域坐标。"""
    mod_root = resolve_module_root(project_dir)
    out_path = mod_root / "data" / "regions.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "map_name": map_name,
        "count": len(regions),
        "regions": [
            {
                "id": int(r.region_id),
                "name": r.name,
                "left": round(float(r.left), 2),
                "bottom": round(float(r.bottom), 2),
                "right": round(float(r.right), 2),
                "top": round(float(r.top), 2),
                "cx": round(float((r.left + r.right) * 0.5), 2),
                "cy": round(float((r.bottom + r.top) * 0.5), 2),
            }
            for r in regions
        ],
    }
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path


# ════════════════════════════════════════════════════════════════════════════
# 5. war3map.doo 装饰物与可破坏物读写（Doodads / Destructables v8/sub11）
# ════════════════════════════════════════════════════════════════════════════

BUILTIN_QUICK_DOODADS: List[Tuple[str, str, str]] = [
    ("LTlt", "洛丹伦夏树 (可破坏)", "destructable"),
    ("FTtw", "洛丹伦秋树 (可破坏)", "destructable"),
    ("WTtw", "洛丹伦雪树 (可破坏)", "destructable"),
    ("ATtr", "灰谷古树 (可破坏)", "destructable"),
    ("LRrk", "洛丹伦岩石", "doodad"),
    ("LTcr", "木箱 (可破坏)", "destructable"),
    ("LTbr", "木桶 (可破坏)", "destructable"),
    ("LTba", "木路障 (可破坏)", "destructable"),
    ("LTg1", "城门 (可破坏)", "destructable"),
    ("LOtz", "火把", "doodad"),
    ("LOar", "箭靶", "doodad"),
    ("LOtr", "马槽", "doodad"),
    ("LOsh", "战矛", "doodad"),
    ("APms", "荧光蘑菇", "doodad"),
    ("APct", "水边芦苇", "doodad"),
    ("AOhs", "中空树桩", "doodad"),
]


@dataclass
class PlacedDoodad:
    type_id: str
    variation: int = 0
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    angle_deg: float = 270.0
    scale_x: float = 1.0
    scale_y: float = 1.0
    scale_z: float = 1.0
    flags: int = 2
    life: int = 100
    creation_id: int = 0


def build_objects_wpm_overlay(
    w3e: W3eMap,
    doodads: Sequence[PlacedDoodad],
    doodad_meta_map: Dict[str, Dict[str, str]],
    load_path_tex_fn: Callable[[str], Optional[object]],
    units: Optional[Sequence[PlacedUnit]] = None,
    unit_meta_map: Optional[Dict[str, Dict[str, str]]] = None,
) -> Tuple[bytearray, bytearray]:
    """返回物件阻挡位与桥面通行掩码。纹理与输出均以西南角为原点，每格 32 单位。"""
    import numpy as np

    pw, ph = w3e.wpm_w, w3e.wpm_h
    block, clear = bytearray(pw * ph), bytearray(pw * ph)
    blocked = np.frombuffer(block, np.uint8).reshape(ph, pw)
    deck = np.frombuffer(clear, np.uint8).reshape(ph, pw)

    # 同一路径的不同物件共用位置批次，建筑不随朝向旋转。
    groups = {}
    for objects, metadata, buildings in ((doodads, doodad_meta_map, False), (units, unit_meta_map, True)):
        if objects is None or not metadata:
            continue
        by_type = {}
        for obj in objects:
            key = obj.type_id
            if key not in by_type:
                meta = metadata.get(key, {})
                path = (meta.get("path_tex") or "").strip()
                walkable = not buildings and str(meta.get("walkable", "0")).strip() == "1"
                by_type[key] = groups.setdefault((path, walkable), ([], [], [])) if path else None
            batch = by_type[key]
            if batch is not None:
                batch[0].append(obj.x)
                batch[1].append(obj.y)
                batch[2].append(0.0 if buildings else obj.angle_deg)

    textures = {}
    rotations = {}
    for (path, walkable), (xs, ys, angles) in groups.items():
        if path not in textures:
            raw = load_path_tex_fn(path)
            textures[path] = None if raw is None else np.asarray(raw, dtype=np.uint8)
        texture = textures[path]
        if texture is None or not texture.size:
            continue
        if texture.ndim != 2:
            raise ValueError(f"Expected a 2D pathing texture: {path}")
        cx = (np.asarray(xs, dtype=float) - float(w3e.center_x)) / 32.0
        cy = (np.asarray(ys, dtype=float) - float(w3e.center_y)) / 32.0
        steps = np.rint((np.asarray(angles, dtype=float) % 360.0) / 90.0).astype(np.int8) % 4
        for k in range(4):
            selected = steps == k
            if not selected.any():
                continue
            if (path, k) not in rotations:
                rotations[path, k] = np.rot90(texture, k)
            grid = rotations[path, k]
            gh, gw = grid.shape
            x = np.rint(cx[selected] - gw * 0.5).astype(np.intp)
            y = np.rint(cy[selected] - gh * 0.5).astype(np.intp)
            inside = (x >= 0) & (x + gw <= pw) & (y >= 0) & (y + gh <= ph)
            starts = y[inside] * pw + x[inside]
            if starts.size:
                # 分批限制临时索引内存。at 保证同一子格多次命中时所有阻挡位都会保留。
                row, col = np.indices(grid.shape, dtype=np.intp)
                offsets = (row * pw + col).ravel()
                flags = grid.ravel()
                chunk = max(1, 262144 // grid.size)
                for i in range(0, starts.size, chunk):
                    indices = starts[i:i + chunk, None] + offsets
                    np.bitwise_or.at(blocked.ravel(), indices, flags)
                    if walkable:
                        deck.ravel()[indices[:, (flags & 0x02) == 0]] = 1

            # 仅边界物件需要逐个裁切。
            edge = ~inside & (x < pw) & (y < ph) & (x + gw > 0) & (y + gh > 0)
            for x0, y0 in zip(x[edge], y[edge]):
                left, bottom = max(0, x0), max(0, y0)
                right, top = min(pw, x0 + gw), min(ph, y0 + gh)
                stamp = grid[bottom - y0:top - y0, left - x0:right - x0]
                blocked[bottom:top, left:right] |= stamp
                if walkable:
                    deck[bottom:top, left:right] |= (stamp & 0x02) == 0
    return block, clear


def load_doodads_doo(doo_path: Path) -> List[PlacedDoodad]:
    """解析标准魔兽3 war3map.doo (v8/sub11) 装饰物与可破坏物摆放列表。"""
    if not doo_path.is_file():
        return []
    raw = doo_path.read_bytes()
    if len(raw) < 16 or raw[:4] != b"W3do":
        return []
    ver, subver, count = struct.unpack_from("<III", raw, 4)
    off = 16
    out: List[PlacedDoodad] = []
    for i in range(count):
        if off + 42 > len(raw):
            break
        tid = raw[off : off + 4].decode("ascii", errors="replace")
        var = struct.unpack_from("<I", raw, off + 4)[0]
        x, y, z, ang_rad, sx, sy, sz = struct.unpack_from("<7f", raw, off + 8)
        flags, life = struct.unpack_from("<BB", raw, off + 36)
        off += 38
        if ver >= 8:
            if off + 8 > len(raw):
                break
            _item_ptr, num_sets = struct.unpack_from("<iI", raw, off)
            off += 8
            for _ in range(num_sets):
                if off + 4 > len(raw):
                    break
                n_items = struct.unpack_from("<I", raw, off)[0]
                off += 4 + n_items * 8
        if off + 4 > len(raw):
            break
        cid = struct.unpack_from("<I", raw, off)[0]
        off += 4
        out.append(
            PlacedDoodad(
                type_id=tid,
                variation=int(var),
                x=float(x),
                y=float(y),
                z=float(z),
                angle_deg=float(math.degrees(ang_rad)),
                scale_x=float(sx) if sx > 0.05 else 1.0,
                scale_y=float(sy) if sy > 0.05 else 1.0,
                scale_z=float(sz) if sz > 0.05 else 1.0,
                flags=int(flags),
                life=int(life),
                creation_id=int(cid if cid > 0 else i + 1),
            )
        )
    return out


def save_doodads_doo(doo_path: Path, doodads: Sequence[PlacedDoodad]) -> None:
    """写出标准魔兽3 TFT war3map.doo (v8, subver 11)。"""
    buf = bytearray()
    buf.extend(struct.pack("<4sIII", b"W3do", 8, 11, len(doodads)))
    for i, d in enumerate(doodads):
        tid_b = (d.type_id or "LTlt").encode("ascii", errors="ignore")[:4].ljust(4, b" ")
        buf.extend(tid_b)
        buf.extend(struct.pack("<I", max(0, int(d.variation))))
        buf.extend(
            struct.pack(
                "<7f",
                float(d.x),
                float(d.y),
                float(d.z),
                float(math.radians(d.angle_deg)),
                max(0.1, float(d.scale_x)),
                max(0.1, float(d.scale_y)),
                max(0.1, float(d.scale_z)),
            )
        )
        buf.extend(struct.pack("<BB", int(d.flags) & 0xFF, max(0, min(100, int(d.life)))))
        buf.extend(struct.pack("<iII", -1, 0, int(d.creation_id if d.creation_id > 0 else i + 1)))
    # 特殊装饰物尾段（special_ver=0, special_cnt=0）
    buf.extend(struct.pack("<II", 0, 0))
    doo_path.parent.mkdir(parents=True, exist_ok=True)
    doo_path.write_bytes(bytes(buf))


def export_scene_groups_json(
    project_dir: Path,
    map_name: str,
    folders: Sequence[str],
    item_folder_map: Dict[str, str],
    units: Sequence[PlacedUnit],
    doodads: Sequence[PlacedDoodad],
    unit_name_map: Dict[str, str],
    doodad_name_map: Dict[str, str],
) -> Path:
    """导出 src/data/scene_groups.json，让 Python 玩法脚本可直接按场景大纲文件夹名读取单位与装饰物坐标。"""
    mod_root = resolve_module_root(project_dir)
    out_path = mod_root / "data" / "scene_groups.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    groups: Dict[str, Dict[str, List[Dict[str, object]]]] = {
        fname: {"units": [], "doodads": []} for fname in folders
    }
    for idx, u in enumerate(units):
        ikey = f"unit:{u.creation_id if u.creation_id > 0 else idx + 1}"
        fname = item_folder_map.get(ikey)
        if not fname:
            continue
        groups.setdefault(fname, {"units": [], "doodads": []})["units"].append(
            {
                "type_id": u.type_id,
                "name": unit_name_map.get(u.type_id, u.type_id),
                "player": int(u.player),
                "x": round(float(u.x), 2),
                "y": round(float(u.y), 2),
                "z": round(float(u.z), 2),
                "angle": round(float(u.angle_deg), 1),
                "scale": round(float(u.scale), 2),
                "creation_id": int(u.creation_id),
            }
        )
    for idx, d in enumerate(doodads):
        ikey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
        fname = item_folder_map.get(ikey)
        if not fname:
            continue
        groups.setdefault(fname, {"units": [], "doodads": []})["doodads"].append(
            {
                "type_id": d.type_id,
                "name": doodad_name_map.get(d.type_id, d.type_id),
                "variation": int(d.variation),
                "x": round(float(d.x), 2),
                "y": round(float(d.y), 2),
                "z": round(float(d.z), 2),
                "angle": round(float(d.angle_deg), 1),
                "scale": round(float(d.scale_x), 2),
                "creation_id": int(d.creation_id),
            }
        )
    payload = {"map_name": map_name, "folders": list(groups.keys()), "groups": groups}
    total_items = sum(len(g["units"]) + len(g["doodads"]) for g in groups.values())
    if total_items > 500:
        # 海量装饰物场景下使用紧凑 JSON，体积极速缩小 60%+ 且大幅降低主线程序列化与写盘耗时
        txt = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        txt = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    out_path.write_text(txt, encoding="utf-8")
    return out_path
