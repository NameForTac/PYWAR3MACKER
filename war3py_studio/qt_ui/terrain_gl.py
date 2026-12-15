"""GPU 硬件加速 OpenGL 3D 魔兽地形与真实 MDX 单位视口（QOpenGLWidget）。

特性：
- 全 GPU 深度缓冲（GL_DEPTH_TEST）+ 硬件光照（GL_LIGHT0）+ 顶点数组批量绘制，稳定 60-120 FPS
- 实时 3D 地形网格（地表纹理色 + 悬崖岩壁 + 荒芜腐地 + 边界黑幕 + 通行图叠加 + 透明水面 + 可选网格）
- 真实 3D MDX 单位模型硬件渲染（自动读取自定义 resource/assets 与魔兽 MPQ，支持队伍色、缩放与朝向）
- 贴地 3D 圆形/方形笔刷预览圈（悬停与拖动全程实时跟随）、3D 区域矩形框、右下角交互小地图
"""

from __future__ import annotations

import ctypes
import math
import time
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np
from OpenGL import GL
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QSurfaceFormat, QWheelEvent
from PySide6.QtOpenGLWidgets import QOpenGLWidget

from ..terrain_editor.mdx_renderer import MdxMesh, MdxTexturedModel, War3AssetLoader
from ..terrain_editor.camera import WECamera
from .terrain_gl_hud import TerrainGLHudMixin
from ..terrain_editor.store import (
    OWNER_COLOR_MAP,
    MapRegion,
    PlacedDoodad,
    PlacedUnit,
    W3eMap,
    tile_label_and_rgb,
)

# 魔兽3 常用地表代码 -> MPQ 原版 BLP1 贴图路径映射
_TILE_CODE_TO_BLP: Dict[str, str] = {
    "Ldrt": r"TerrainArt\LordaeronSummer\Lords_Dirt.blp",
    "Ldro": r"TerrainArt\LordaeronSummer\Lords_DirtRough.blp",
    "Ldrg": r"TerrainArt\LordaeronSummer\Lords_DirtGrass.blp",
    "Lrok": r"TerrainArt\LordaeronSummer\Lords_Rock.blp",
    "Lgrs": r"TerrainArt\LordaeronSummer\Lords_Grass.blp",
    "Lgrd": r"TerrainArt\LordaeronSummer\Lords_GrassDark.blp",
    "Adrt": r"TerrainArt\Ashenvale\Ashen_Dirt.blp",
    "Agrs": r"TerrainArt\Ashenvale\Ashen_Grass.blp",
    "Arck": r"TerrainArt\Ashenvale\Ashen_Rock.blp",
    "Bdrt": r"TerrainArt\Barrens\Barrens_Dirt.blp",
    "Bgrr": r"TerrainArt\Barrens\Barrens_Grass.blp",
    "Cdrt": r"TerrainArt\Felwood\Felwood_Dirt.blp",
    "Cgrs": r"TerrainArt\Felwood\Felwood_Grass.blp",
    "Fdrt": r"TerrainArt\LordaeronFall\Lordf_Dirt.blp",
    "Fgrs": r"TerrainArt\LordaeronFall\Lordf_Grass.blp",
    "Wdrt": r"TerrainArt\LordaeronWinter\Lordw_Dirt.blp",
    "Wsnw": r"TerrainArt\LordaeronWinter\Lordw_Snow.blp",
    "Wgrs": r"TerrainArt\LordaeronWinter\Lordw_Grass.blp",
    "Vdrt": r"TerrainArt\Village\Village_Dirt.blp",
    "Vgrs": r"TerrainArt\Village\Village_GrassShort.blp",
    "Ydrt": r"TerrainArt\Cityscape\City_Dirt.blp",
    "Ysqd": r"TerrainArt\Cityscape\City_SquareTiles.blp",
    "Ddrt": r"TerrainArt\Dungeon\Cave_Dirt.blp",
    "__cliff__": r"ReplaceableTextures\Cliff\Cliff0.blp",
    "__cliff_rock__": r"TerrainArt\LordaeronSummer\Lords_Dirt.blp",
    "__blight__": r"TerrainArt\Blight\Lords_Blight.blp",
    "__water__": r"ReplaceableTextures\Water\Water00.blp",
}


def _parse_cliff_mdx_raw(raw: bytes) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """解析魔兽原版 Doodads\\Terrain\\Cliffs\\CliffsXXXX0.mdx，返回展开后的 (verts, norms, uvs)。"""
    import struct
    if not raw or len(raw) < 16 or raw[:4] != b"MDLX":
        return None
    off = 4
    total = len(raw)
    all_v, all_n, all_uv = [], [], []
    while off + 8 <= total:
        tag = raw[off : off + 4]
        sz = struct.unpack_from("<I", raw, off + 4)[0]
        chunk = raw[off + 8 : off + 8 + sz]
        off += 8 + sz
        if tag != b"GEOS":
            continue
        p = 0
        while p + 4 <= len(chunk):
            gsz = struct.unpack_from("<I", chunk, p)[0]
            if gsz <= 8 or p + gsz > len(chunk):
                break
            gc = chunk[p : p + gsz]
            p += gsz
            try:
                pos = 4
                if gc[pos : pos + 4] != b"VRTX":
                    continue
                vc = struct.unpack_from("<I", gc, pos + 4)[0]
                verts = np.frombuffer(gc, dtype="<f4", count=vc * 3, offset=pos + 8).reshape(vc, 3).copy()
                pos += 8 + vc * 12
                norms = None
                if gc[pos : pos + 4] == b"NRMS":
                    nc = struct.unpack_from("<I", gc, pos + 4)[0]
                    norms = np.frombuffer(gc, dtype="<f4", count=nc * 3, offset=pos + 8).reshape(nc, 3).copy()
                    pos += 8 + nc * 12
                if gc[pos : pos + 4] == b"PTYP":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] == b"PCNT":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] != b"PVTX":
                    continue
                ic = struct.unpack_from("<I", gc, pos + 4)[0]
                idx = np.frombuffer(gc, dtype="<u2", count=ic, offset=pos + 8).astype(np.int32)
                pos += 8 + ic * 2
                if gc[pos : pos + 4] == b"GNDX":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0]
                if gc[pos : pos + 4] == b"MTGC":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                if gc[pos : pos + 4] == b"MATS":
                    pos += 8 + struct.unpack_from("<I", gc, pos + 4)[0] * 4
                pos += 12 + 28
                ext_cnt = struct.unpack_from("<I", gc, pos)[0]
                pos += 4 + ext_cnt * 28
                uvs = None
                if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVAS":
                    pos += 8
                    if pos + 8 <= len(gc) and gc[pos : pos + 4] == b"UVBS":
                        uc = struct.unpack_from("<I", gc, pos + 4)[0]
                        uvs = np.frombuffer(gc, dtype="<f4", count=uc * 2, offset=pos + 8).reshape(uc, 2).copy()
                if uvs is None:
                    uvs = np.zeros((vc, 2), dtype=np.float32)
                if norms is None:
                    norms = np.tile(np.array([0.0, 0.0, 1.0], dtype=np.float32), (vc, 1))
                all_v.append(verts[idx])
                all_n.append(norms[idx])
                all_uv.append(uvs[idx])
            except Exception:
                continue
    if not all_v:
        return None
    return (
        np.ascontiguousarray(np.concatenate(all_v, axis=0), dtype=np.float32),
        np.ascontiguousarray(np.concatenate(all_n, axis=0), dtype=np.float32),
        np.ascontiguousarray(np.concatenate(all_uv, axis=0), dtype=np.float32),
    )


def _hex_to_rgb_f(h: str) -> Tuple[float, float, float]:
    s = h.lstrip("#")
    if len(s) == 6:
        return (int(s[0:2], 16) / 255.0, int(s[2:4], 16) / 255.0, int(s[4:6], 16) / 255.0)
    return (0.96, 0.62, 0.04)


class TerrainGLWidget(QOpenGLWidget, TerrainGLHudMixin):
    """硬件加速 OpenGL 3D WE 视口。"""

    sig_left_down = Signal(float, float)       # (gx, gy)
    sig_left_drag = Signal(float, float)       # (gx, gy)
    sig_left_up = Signal()
    sig_hover = Signal(float, float)           # (gx, gy)
    sig_select_hit = Signal(int)               # unit_idx or -1
    sig_select_doodad = Signal(int)            # doodad_idx or -1
    sig_box_select = Signal(list, list)        # (unit_idxs, doodad_idxs)
    sig_eyedropper = Signal(float, float, int, int)  # (gx, gy, hit_u, hit_d)
    sig_wheel_modifier = Signal(str, int)      # ("alt"|"shift"|"ctrl", +1|-1)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        fmt = QSurfaceFormat()
        fmt.setDepthBufferSize(24)
        fmt.setSamples(4)
        self.setFormat(fmt)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self._w3e: Optional[W3eMap] = None
        self._units: List[PlacedUnit] = []
        self._doodads: List[PlacedDoodad] = []
        self._regions: List[MapRegion] = []
        self._unit_name_map: Dict[str, str] = {}
        self._unit_meta_map: Dict[str, Dict[str, str]] = {}
        self._doodad_meta_map: Dict[str, Dict[str, str]] = {}
        self._asset_loader: Optional[War3AssetLoader] = None

        self._selected_unit_idx: Optional[int] = None
        self._selected_doodad_idx: Optional[int] = None
        self._selected_unit_idxs: set[int] = set()
        self._selected_doodad_idxs: set[int] = set()
        self._hidden_scene_keys: set[str] = set()
        self._box_select_start: Optional[QPointF] = None
        self._box_select_cur: Optional[QPointF] = None
        self._selected_region_idx: Optional[int] = None
        self._place_preview: Tuple[str, int, float, float] = ("hfoo", 0, 270.0, 1.0)
        self._place_doodad_preview: Tuple[str, int, float, float] = ("LTlt", 0, 270.0, 1.0)
        self._doodad_place_mode: str = "single"
        self._placement_overlay_guide: List[Tuple[float, float]] = []
        self._placement_overlay_points: List[Tuple[float, float]] = []
        self._placement_overlay_closed: bool = False
        self._placement_overlay_label: str = ""
        self._region_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None

        self._tool = "tex"
        self._brush_radius = 2
        self._brush_shape = "circle"
        self._show_grid = False
        self._grid_level: int = 0           # 0 | 512 | 128 | 64 | 32
        self._snap_units: int = 0           # 0 | 32 | 64 | 128 | 512
        self._show_pathing = False
        self._pathing_mode: str = "off"     # "off" | "basic" | "buildable" | "wpm_fine" | "walk_only" | "fly_only" | "water_nav" | "slope_heat" | "blight_bound"
        self._hover_grid: Optional[Tuple[float, float]] = None

        self.cam = WECamera()

        # GPU 地形分纹理批次：基底层(不透明) + 16格四角透明过渡叠加层(按优先级升序)
        self._mesh_dirty = True
        self._wpm_grid_cache: Optional[bytearray] = None
        self._wpm_vbo_cache: Optional[Tuple[str, np.ndarray, np.ndarray]] = None
        self._wpm_lines_cache: Optional[np.ndarray] = None
        # 多级地形网格 NumPy 向量化顶点缓存（替代每帧数十万次 Python glVertex3f 调用，提速 100x+）
        self._grid_512_verts: Optional[np.ndarray] = None
        self._grid_128_verts: Optional[np.ndarray] = None
        self._grid_64_cache: Optional[Tuple[int, int, np.ndarray]] = None
        self._grid_32_cache: Optional[Tuple[int, int, np.ndarray]] = None
        # GPU VBO 静态顶点缓存（地形/网格/WPM/装饰物分块一次上传显存，避免每帧从 CPU 重复拷贝数百 MB 顶点）
        self._vbo_supported: bool = False
        self._stale_vbos: List[int] = []
        self._terr_batch_vbos: Dict[str, Tuple[int, int, int, int, int]] = {}
        self._terr_overlay_vbos: List[Tuple[str, int, int, int, int, int]] = []
        self._shadow_overlay_vbo: Optional[Tuple[int, int, int]] = None
        self._wpm_quad_vbo: Optional[Tuple[int, int, int]] = None
        self._wpm_lines_vbo: Optional[Tuple[int, int]] = None
        self._grid_512_vbo: Optional[Tuple[int, int]] = None
        self._grid_128_vbo: Optional[Tuple[int, int]] = None
        self._last_paint_ms: float = 0.0
        self._last_hover_ray_t: float = 0.0
        self._last_hover_emit_t: float = 0.0
        self._gw = 0
        self._gh = 0
        self._Z_grid: Optional[np.ndarray] = None
        self._terr_batches: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        self._terr_overlay_batches: List[Tuple[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = []
        self._shadow_overlay_batch: Optional[Tuple[np.ndarray, np.ndarray]] = None  # (verts_f32, uvs_f32)
        self._shadow_gl_tex: int = 0
        self._shadow_img_rgba: Optional[Tuple[int, int, bytes]] = None
        self._gl_tex_cache: Dict[str, int] = {}
        self._gl_tex_meta: Dict[str, Tuple[bool, int, int]] = {}  # tex_key -> (is_atlas, cols, rows)
        self._custom_tex_overrides: Dict[str, str] = {}  # tile_code -> local image path (.blp/.png/.tga/.jpg)
        self._cliff_mdx_cache: Dict[str, Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
        self._water_verts: Optional[np.ndarray] = None
        self._water_uvs: Optional[np.ndarray] = None
        self._water_cols: Optional[np.ndarray] = None
        # 魔兽原版岸浪发射点：(mx, my, z_w, nx_to_shore, ny_to_shore, phase)
        self._shore_emitters: List[Tuple[float, float, float, float, float, float]] = []
        self._shore_gl_tex: int = 0
        self._shore_tex_loaded: bool = False
        self._water_anim_tex_ids: List[int] = []
        self._water_anim_loaded: bool = False
        self._water_frame_idx: int = 0
        self._anim_tick_count: int = 0
        self._anim_t0: float = time.perf_counter()
        self._water_timer = QTimer(self)
        self._water_timer.setInterval(33)  # 30 FPS 驱动单位 Stand 骨骼动画，水面每 2 帧步进保持 15 FPS
        self._water_timer.timeout.connect(self._on_anim_tick)

        # 魔兽3 光照时段 (noon/dawn/dusk/night/dungeon) 与实时天气系统 (none/RAlr/RAhr/SNls/SNhs/WOlw/LRaa/FDwh/FDbl)
        self._light_preset: str = "noon"
        self._weather_id: str = "none"
        self._weather_rng = np.random.default_rng(2026)
        self._weather_pos: Optional[np.ndarray] = None  # (N, 3) 相对相机焦点的局部粒子坐标
        self._weather_seed: Optional[np.ndarray] = None  # (N,) 粒子相位偏移

        # 真实 UV 贴图 MDX 模型缓存：model_path_low -> Optional[MdxTexturedModel]
        self._mdx_tex_cache: Dict[str, Optional[MdxTexturedModel]] = {}
        self._unit_gl_tex_cache: Dict[str, int] = {}

        # 装饰物空间分块静态合批缓存（大幅加速数千棵树/装饰物渲染与向量化拾取）
        self._doodad_batch_dirty: bool = True
        self._doodad_dirty_chunks: Optional[Set[Tuple[int, int]]] = None  # None=全量重建，非空集合=仅重建受影响分块
        self._doodad_xyz_dirty: bool = True
        self._doodad_xyz: Optional[np.ndarray] = None  # (N, 3) float32 (x, y, rz)
        self._doodad_chunk_map: Dict[Tuple[int, int], Tuple[np.ndarray, List[List]]] = {}
        self._doodad_idx_chunk: Dict[int, Tuple[int, int]] = {}
        self._doodad_chunks: List[Tuple[np.ndarray, List[List]]] = []
        self._doodad_chunk_corners: Optional[np.ndarray] = None  # (C*8, 3) float32
        self._doodad_batch_excluded: Set[int] = set()
        self._doodad_rest_pose_cache: Dict[Tuple[str, int], Tuple[Optional[MdxTexturedModel], List]] = {}

        # 右下角小地图缓存
        self._minimap_size = 136
        self._minimap_dirty = True
        self._minimap_pm: Optional[QPixmap] = None
        self._minimap_rect = QRectF()
        self._dragging_minimap = False

        # 鼠标拖动状态
        self._drag_mode = ""  # "left" | "pan" | "orbit"
        self._last_mouse: Optional[QPointF] = None

        # 地形魔棒/框选选区与粘贴预览状态
        self._terrain_sel_verts: Set[Tuple[int, int]] = set()
        self._terrain_sel_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None
        self._terrain_lasso_pts: List[Tuple[float, float]] = []
        self._terrain_lasso_active: bool = False
        self._terrain_paste_offsets: List[Tuple[int, int]] = []
        self._terrain_paste_size: Tuple[int, int] = (0, 0)
        self._terrain_paste_active: bool = False

    # ── 外部状态同步 API ─────────────────────────────────────────────────────
    def set_scene(
        self,
        w3e: Optional[W3eMap],
        units: List[PlacedUnit],
        regions: List[MapRegion],
        unit_name_map: Dict[str, str],
        unit_meta_map: Dict[str, Dict[str, str]],
        asset_loader: War3AssetLoader,
    ) -> None:
        self._w3e = w3e
        self._units = units
        self._regions = regions
        self._unit_name_map = unit_name_map
        self._unit_meta_map = unit_meta_map
        self._asset_loader = asset_loader
        self._mdx_tex_cache.clear()
        self._cliff_mdx_cache.clear()
        self._doodad_rest_pose_cache.clear()
        self.mark_doodads_dirty()
        self._clear_gl_texture_dict(self._unit_gl_tex_cache)
        self._clear_gl_texture_dict(self._gl_tex_cache)
        self._gl_tex_meta.clear()
        self._water_anim_tex_ids.clear()
        self._water_anim_loaded = False
        self._shore_tex_loaded = False
        self._Z_grid = None
        self._release_all_vbos()
        self._grid_512_verts = None
        self._grid_128_verts = None
        self._grid_64_cache = None
        self._grid_32_cache = None
        self._xy_grid_cache = None
        self._w3i_bounds_cache = None
        self._shd_cache_loaded = False
        self._shd_cached_rgba = None
        self._shadow_img_rgba = None
        self._shadow_overlay_batch = None
        self._minimap_pm = None
        self._hover_grid = None
        self._terrain_sel_verts.clear()
        self._terrain_sel_drag = None
        self._terrain_lasso_pts.clear()
        self._terrain_lasso_active = False
        self._terrain_paste_active = False
        self.mark_terrain_dirty()

    def _queue_vbo_delete(self, vbo_id: int) -> None:
        if vbo_id > 0:
            self._stale_vbos.append(int(vbo_id))

    def _flush_stale_vbos(self) -> None:
        if not self._stale_vbos:
            return
        ids = self._stale_vbos
        self._stale_vbos = []
        if self._vbo_supported and ids:
            try:
                GL.glDeleteBuffers(len(ids), ids)
            except Exception:
                pass

    def _release_terrain_vbos(self) -> None:
        for vbo_id, *_ in self._terr_batch_vbos.values():
            self._queue_vbo_delete(vbo_id)
        self._terr_batch_vbos.clear()
        for _tk, vbo_id, *_ in self._terr_overlay_vbos:
            self._queue_vbo_delete(vbo_id)
        self._terr_overlay_vbos.clear()
        if self._shadow_overlay_vbo is not None:
            self._queue_vbo_delete(self._shadow_overlay_vbo[0])
            self._shadow_overlay_vbo = None
        if self._grid_512_vbo is not None:
            self._queue_vbo_delete(self._grid_512_vbo[0])
            self._grid_512_vbo = None
        if self._grid_128_vbo is not None:
            self._queue_vbo_delete(self._grid_128_vbo[0])
            self._grid_128_vbo = None

    def _release_wpm_vbos(self) -> None:
        if self._wpm_quad_vbo is not None:
            self._queue_vbo_delete(self._wpm_quad_vbo[0])
            self._wpm_quad_vbo = None
        if self._wpm_lines_vbo is not None:
            self._queue_vbo_delete(self._wpm_lines_vbo[0])
            self._wpm_lines_vbo = None

    def _release_chunk_vbos(self, batches: Sequence) -> None:
        for b in batches:
            if len(b) >= 8 and b[7] is not None:
                self._queue_vbo_delete(b[7][0])

    def _release_all_doodad_vbos(self) -> None:
        for _c8, batches in self._doodad_chunk_map.values():
            self._release_chunk_vbos(batches)
        self._doodad_chunk_map.clear()
        self._doodad_idx_chunk.clear()
        self._doodad_chunks = []
        self._doodad_chunk_corners = None

    def _release_all_vbos(self) -> None:
        self._release_terrain_vbos()
        self._release_wpm_vbos()
        self._release_all_doodad_vbos()

    def _upload_vbo_arrays(self, *arrays: Optional[np.ndarray]) -> Tuple[int, List[int]]:
        """将多个连续 float32 数组打包上传至单个 GPU VBO，返回 (vbo_id, offsets)。"""
        offsets: List[int] = []
        total_bytes = 0
        c_arrays: List[Optional[np.ndarray]] = []
        for a in arrays:
            if a is not None and a.nbytes > 0:
                ca = a if (a.dtype == np.float32 and a.flags["C_CONTIGUOUS"]) else np.ascontiguousarray(a, dtype=np.float32)
                offsets.append(total_bytes)
                total_bytes += ca.nbytes
                c_arrays.append(ca)
            else:
                offsets.append(-1)
                c_arrays.append(None)
        if total_bytes <= 0 or not self._vbo_supported:
            return 0, offsets
        vbo_id = int(GL.glGenBuffers(1))
        if vbo_id <= 0:
            return 0, offsets
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vbo_id)
        GL.glBufferData(GL.GL_ARRAY_BUFFER, total_bytes, None, GL.GL_STATIC_DRAW)
        for ca, off in zip(c_arrays, offsets):
            if ca is not None and off >= 0:
                GL.glBufferSubData(GL.GL_ARRAY_BUFFER, off, ca.nbytes, ca)
        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        return vbo_id, offsets

    def _clear_gl_texture_dict(self, tex_dict: Dict[str, int]) -> None:
        if not tex_dict:
            return
        tids = [int(t) for t in tex_dict.values() if isinstance(t, int) and t > 0]
        tex_dict.clear()
        if tids and self.isValid():
            try:
                self.makeCurrent()
                GL.glDeleteTextures(tids)
                self.doneCurrent()
            except Exception:
                pass

    def invalidate_asset_caches(self, include_terrain_tex: bool = True) -> None:
        """热重载外部模型与贴图资源缓存（保留当前镜头与未保存地形编辑）。"""
        self._mdx_tex_cache.clear()
        self._cliff_mdx_cache.clear()
        self._doodad_rest_pose_cache.clear()
        self.mark_doodads_dirty()
        self._clear_gl_texture_dict(self._unit_gl_tex_cache)
        if include_terrain_tex:
            self._clear_gl_texture_dict(self._gl_tex_cache)
            self._gl_tex_meta.clear()
            self._custom_tex_overrides.clear()
            self._water_anim_tex_ids.clear()
            self._water_anim_loaded = False
            self._shore_tex_loaded = False
            self._minimap_pm = None
            self._minimap_dirty = True
            self.mark_terrain_dirty()
        self.update()

    def set_terrain_selection(
        self,
        verts: Optional[Set[Tuple[int, int]]] = None,
        drag_rect: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None,
    ) -> None:
        if verts is not None:
            self._terrain_sel_verts = set(verts)
        self._terrain_sel_drag = drag_rect
        self.update()

    def set_terrain_lasso(
        self,
        pts: Optional[List[Tuple[float, float]]] = None,
        active: bool = False,
    ) -> None:
        self._terrain_lasso_pts = list(pts) if pts else []
        self._terrain_lasso_active = bool(active)
        self.update()

    def set_terrain_paste_preview(
        self,
        offsets: Optional[List[Tuple[int, int]]] = None,
        size: Tuple[int, int] = (0, 0),
        active: bool = False,
    ) -> None:
        self._terrain_paste_offsets = list(offsets) if offsets else []
        self._terrain_paste_size = (int(size[0]), int(size[1]))
        self._terrain_paste_active = bool(active)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._sync_anim_timer()
        self.update()

    def _has_animated_units(self) -> bool:
        if self._tool == "place_unit" and self._hover_grid is not None:
            return True
        return any(u.type_id != "sloc" for u in self._units)

    def _sync_anim_timer(self) -> None:
        need = (
            (self._water_verts is not None)
            or (self._weather_id not in ("none", "FDwh", "FDbl"))
            or self._has_animated_units()
        )
        if need and self.isVisible():
            if not self._water_timer.isActive():
                self._water_timer.start()
        elif not need:
            self._water_timer.stop()

    def _on_anim_tick(self) -> None:
        self._anim_tick_count += 1
        has_w = self._water_verts is not None
        has_p = self._weather_id not in ("none", "FDwh", "FDbl")
        has_u = self._has_animated_units()
        if (has_w or has_p or has_u) and self.isVisible():
            if has_w and self._water_anim_tex_ids and (self._anim_tick_count % 2 == 0):
                self._water_frame_idx = (self._water_frame_idx + 1) % len(self._water_anim_tex_ids)
            if has_p and self._weather_pos is not None:
                self._step_weather_particles(0.033)
            # 自适应帧率保护：若单帧耗时较高则自动拉长动画间隔，防止阻塞主线程事件队列
            want_ms = 33 if self._last_paint_ms < 22.0 else min(160, max(50, int(self._last_paint_ms * 2.2)))
            if self._water_timer.interval() != want_ms:
                self._water_timer.setInterval(want_ms)
            self.update()
        else:
            self._water_timer.stop()

    def set_lighting_preset(self, preset: str) -> None:
        """切换魔兽3 DNC 昼夜光照时段：noon / dawn / dusk / night / dungeon（自动重算太阳方向地面阴影）。"""
        np_val = preset or "noon"
        if np_val != self._light_preset:
            self._light_preset = np_val
            self._mesh_dirty = True
        self.update()

    def set_weather(self, weather_id: str) -> None:
        """切换魔兽3 原版天气效果（TerrainArt\\Weather.slk ID）：none / RAlr / RAhr / SNls / SNhs / WOlw / LRaa / FDwh / FDbl。"""
        wid = weather_id or "none"
        if wid == self._weather_id:
            return
        self._weather_id = wid
        self._init_weather_particles()
        self._sync_anim_timer()
        self.update()

    def _init_weather_particles(self) -> None:
        wid = self._weather_id
        counts = {"RAlr": 260, "RAhr": 620, "SNls": 220, "SNhs": 540, "WOlw": 130, "LRaa": 14}
        n = counts.get(wid, 0)
        if n <= 0:
            self._weather_pos = None
            self._weather_seed = None
            return
        rng = self._weather_rng
        pos = np.empty((n, 3), dtype=np.float32)
        if wid == "LRaa":
            pos[:, 0] = rng.uniform(-1100.0, 1100.0, n)
            pos[:, 1] = rng.uniform(-1100.0, 1100.0, n)
            pos[:, 2] = rng.uniform(0.0, 80.0, n)
        else:
            pos[:, 0] = rng.uniform(-1400.0, 1400.0, n)
            pos[:, 1] = rng.uniform(-1400.0, 1400.0, n)
            pos[:, 2] = rng.uniform(0.0, 1150.0, n)
        self._weather_pos = pos
        self._weather_seed = rng.uniform(0.0, 6.28318, n).astype(np.float32)

    def _step_weather_particles(self, dt: float) -> None:
        pos = self._weather_pos
        seed = self._weather_seed
        if pos is None or seed is None:
            return
        wid = self._weather_id
        t = self._anim_tick_count * dt
        if wid in ("RAlr", "RAhr"):
            vz = -1450.0 if wid == "RAhr" else -1050.0
            vx = -220.0 if wid == "RAhr" else -90.0
            pos[:, 0] += vx * dt
            pos[:, 2] += vz * dt
        elif wid in ("SNls", "SNhs"):
            vz = -210.0 if wid == "SNhs" else -125.0
            vx = (-160.0 if wid == "SNhs" else -50.0) + np.sin(t * 1.8 + seed) * 55.0
            vy = np.cos(t * 1.4 + seed) * 45.0
            pos[:, 0] += vx * dt
            pos[:, 1] += vy * dt
            pos[:, 2] += vz * dt
        elif wid == "WOlw":
            pos[:, 0] += (240.0 + np.sin(t * 2.1 + seed) * 80.0) * dt
            pos[:, 1] += (110.0 + np.cos(t * 1.7 + seed) * 70.0) * dt
            pos[:, 2] += (-95.0 + np.sin(t * 3.0 + seed) * 40.0) * dt
        else:
            return
        # 循环包裹在镜头焦点周围 2800x2800x1150 盒内
        pos[:, 0] = ((pos[:, 0] + 1400.0) % 2800.0) - 1400.0
        pos[:, 1] = ((pos[:, 1] + 1400.0) % 2800.0) - 1400.0
        below = pos[:, 2] < -120.0
        if np.any(below):
            pos[below, 2] = 1100.0 + self._weather_rng.uniform(0.0, 120.0, int(below.sum()))

    def _current_lighting_params(self) -> Tuple[Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], Tuple[float, ...], float, float]:
        """返回当前 DNC 时段 + 天气叠加后的 (clear_rgba, amb_rgba, diff_rgba, sun_dir, fog_rgba, fog_start, fog_end)。"""
        # 基础 DNC 时段参数（对齐魔兽3 DNC*Terrain）
        presets = {
            "noon": (
                (0.05, 0.07, 0.10, 1.0),
                (0.16, 0.24, 0.34, 1.0),
                (0.50, 0.68, 0.90, 1.0),
                (-0.64, -0.50, 0.58, 0.0),
                (0.06, 0.09, 0.14, 1.0),
                5200.0,
                16500.0,
            ),
            "dawn": (
                (0.18, 0.14, 0.16, 1.0),
                (0.24, 0.18, 0.24, 1.0),
                (0.84, 0.62, 0.46, 1.0),
                (0.76, -0.35, 0.42, 0.0),
                (0.32, 0.24, 0.26, 1.0),
                3200.0,
                11500.0,
            ),
            "dusk": (
                (0.16, 0.10, 0.12, 1.0),
                (0.22, 0.14, 0.20, 1.0),
                (0.90, 0.48, 0.28, 1.0),
                (-0.78, -0.30, 0.36, 0.0),
                (0.28, 0.17, 0.18, 1.0),
                3000.0,
                11000.0,
            ),
            "night": (
                (0.02, 0.03, 0.08, 1.0),
                (0.06, 0.10, 0.22, 1.0),
                (0.18, 0.28, 0.56, 1.0),
                (-0.25, 0.45, 0.80, 0.0),
                (0.03, 0.05, 0.14, 1.0),
                2600.0,
                9500.0,
            ),
            "dungeon": (
                (0.03, 0.03, 0.04, 1.0),
                (0.10, 0.10, 0.14, 1.0),
                (0.38, 0.34, 0.40, 1.0),
                (-0.20, -0.30, 0.88, 0.0),
                (0.05, 0.05, 0.08, 1.0),
                2000.0,
                7500.0,
            ),
        }
        clear_c, amb, diff, sun, fog_c, f0, f1 = presets.get(self._light_preset, presets["noon"])
        wid = self._weather_id
        if wid == "RAhr":
            # 暴雨天色压暗 + 偶尔闪电闪白
            amb = (amb[0] * 0.78, amb[1] * 0.80, amb[2] * 0.86, 1.0)
            diff = (diff[0] * 0.72, diff[1] * 0.75, diff[2] * 0.85, 1.0)
            if (self._anim_tick_count % 97) in (0, 1):
                amb = (min(1.0, amb[0] + 0.35), min(1.0, amb[1] + 0.38), min(1.0, amb[2] + 0.45), 1.0)
            fog_c, f0, f1 = (0.09, 0.12, 0.18, 1.0), 2200.0, 8800.0
        elif wid == "SNhs":
            fog_c, f0, f1 = (0.48, 0.54, 0.64, 1.0), 2100.0, 8200.0
        elif wid == "FDwh":
            fog_c, f0, f1 = (0.72, 0.75, 0.78, 1.0), 1100.0, 4800.0
        elif wid == "FDbl":
            fog_c, f0, f1 = (0.16, 0.28, 0.56, 1.0), 1100.0, 4800.0
        return clear_c, amb, diff, sun, fog_c, f0, f1

    def _draw_weather_particles(self) -> None:
        wid = self._weather_id
        pos = self._weather_pos
        if pos is None or wid in ("none", "FDwh", "FDbl"):
            return
        cx, cy, cz = self.cam.target_x, self.cam.target_y, self.cam.target_z
        wx = pos[:, 0] + cx
        wy = pos[:, 1] + cy
        wz = pos[:, 2] + cz

        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glEnable(GL.GL_BLEND)

        if wid in ("RAlr", "RAhr"):
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glLineWidth(1.4 if wid == "RAhr" else 1.1)
            GL.glColor4f(0.72, 0.84, 0.98, 0.52 if wid == "RAhr" else 0.42)
            dx = -16.0 if wid == "RAhr" else -6.0
            dz = -92.0 if wid == "RAhr" else -64.0
            n = len(wx)
            if n > 0:
                verts = np.empty((n * 2, 3), dtype=np.float32)
                verts[0::2, 0] = wx
                verts[0::2, 1] = wy
                verts[0::2, 2] = wz
                verts[1::2, 0] = wx + dx
                verts[1::2, 1] = wy
                verts[1::2, 2] = wz + dz
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glDrawArrays(GL.GL_LINES, 0, n * 2)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        elif wid in ("SNls", "SNhs", "WOlw"):
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            if wid == "WOlw":
                GL.glPointSize(4.5)
                GL.glColor4f(0.76, 0.66, 0.24, 0.82)
            else:
                GL.glPointSize(4.2 if wid == "SNhs" else 3.2)
                GL.glColor4f(0.95, 0.97, 1.0, 0.85)
            n = len(wx)
            if n > 0:
                verts = np.column_stack((wx, wy, wz)).astype(np.float32, copy=False)
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glDrawArrays(GL.GL_POINTS, 0, n)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        elif wid == "LRaa":
            # 洛丹伦斜射光柱（加法混合体积光束，向量化批渲染）
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE)
            t_pulse = 0.08 + 0.03 * math.sin(self._anim_tick_count * 0.08)
            n = len(wx)
            if n > 0:
                w_beam = 78.0
                verts = np.empty((n * 4, 3), dtype=np.float32)
                verts[0::4, 0] = wx - w_beam
                verts[0::4, 1] = wy
                verts[0::4, 2] = wz + 1150.0
                verts[1::4, 0] = wx + w_beam
                verts[1::4, 1] = wy
                verts[1::4, 2] = wz + 1150.0
                verts[2::4, 0] = wx + w_beam + 260.0
                verts[2::4, 1] = wy + 180.0
                verts[2::4, 2] = wz - 40.0
                verts[3::4, 0] = wx - w_beam + 260.0
                verts[3::4, 1] = wy + 180.0
                verts[3::4, 2] = wz - 40.0
                cols = np.empty((n * 4, 4), dtype=np.float32)
                cols[0::4] = (1.0, 0.96, 0.78, t_pulse)
                cols[1::4] = (1.0, 0.96, 0.78, t_pulse)
                cols[2::4] = (1.0, 0.94, 0.70, 0.0)
                cols[3::4] = (1.0, 0.94, 0.70, 0.0)
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts)
                GL.glColorPointer(4, GL.GL_FLOAT, 0, cols)
                GL.glDrawArrays(GL.GL_QUADS, 0, n * 4)
                GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_LIGHTING)

    def _ensure_water_anim_textures(self) -> int:
        if not self._water_anim_loaded:
            self._water_anim_loaded = True
            if self._asset_loader is not None:
                # 完整加载魔兽原版 45 帧动态水波（Water00~Water44.blp，保留原版自然涟漪质感，不做过曝裁切）
                for fi in range(45):
                    im = self._asset_loader.load_blp(rf"ReplaceableTextures\Water\Water{fi:02d}.blp")
                    if im is None:
                        continue
                    arr = np.array(im.convert("RGB"), dtype=np.float32)
                    arr = np.clip((arr - 135.0) * 1.15 + 140.0, 0.0, 255.0).astype(np.uint8)
                    th, tw, _ = arr.shape
                    tid = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGB, tw, th, 0, GL.GL_RGB, GL.GL_UNSIGNED_BYTE, arr.tobytes())
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    self._water_anim_tex_ids.append(tid)
        if self._water_anim_tex_ids:
            return self._water_anim_tex_ids[self._water_frame_idx % len(self._water_anim_tex_ids)]
        return self._get_terrain_gl_tex("__water__", (38, 72, 196))

    def _ensure_shore_wave_texture(self) -> int:
        if not self._shore_tex_loaded:
            self._shore_tex_loaded = True
            if self._asset_loader is not None:
                im = self._asset_loader.load_blp(r"Textures\ShorelineParticleXY.blp")
                if im is not None:
                    rgba = im.convert("RGBA")
                    tw, th = rgba.size
                    tid = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba.tobytes())
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    self._shore_gl_tex = tid
        return self._shore_gl_tex

    def mark_doodads_dirty(self) -> None:
        """标记装饰物静态分块合批与坐标缓存全量失效（在增删/地形高度变化时调用）。"""
        self._doodad_batch_dirty = True
        self._doodad_dirty_chunks = None
        self._doodad_xyz_dirty = True

    def mark_doodad_indices_dirty(self, idxs: Iterable[int]) -> None:
        """仅标记指定索引装饰物所属的 1~2 个空间分块脏（平移/改高度/改朝向缩放时避免全量重建上万装饰物）。"""
        idx_list = [int(i) for i in idxs if 0 <= int(i) < len(self._doodads)]
        if not idx_list:
            return
        self._doodad_xyz_dirty = True
        if self._doodad_batch_dirty and self._doodad_dirty_chunks is None:
            return
        if not self._doodad_chunk_map:
            self.mark_doodads_dirty()
            return
        dirty: Set[Tuple[int, int]] = set(self._doodad_dirty_chunks) if self._doodad_dirty_chunks is not None else set()
        chunk_sz = 2048.0
        for i in idx_list:
            old_ck = self._doodad_idx_chunk.get(i)
            if old_ck is not None:
                dirty.add(old_ck)
            d = self._doodads[i]
            new_ck = (int(math.floor(float(d.x) / chunk_sz)), int(math.floor(float(d.y) / chunk_sz)))
            dirty.add(new_ck)
        if dirty:
            self._doodad_dirty_chunks = dirty
            self._doodad_batch_dirty = True

    def set_dragging_doodads(self, dragging_idxs: Optional[Set[int]]) -> None:
        """仅在真正拖拽移动装饰物时将其临时移出静态分块，松手或普通点选不触发重建。"""
        want = set(dragging_idxs) if (dragging_idxs and len(dragging_idxs) <= 200) else set()
        if want == self._doodad_batch_excluded:
            return
        changed = want ^ self._doodad_batch_excluded
        self._doodad_batch_excluded = want
        self.mark_doodad_indices_dirty(changed)
        self.update()

    def mark_terrain_dirty(
        self,
        rebuild_minimap: bool = True,
        *,
        mesh_dirty: bool = True,
        doodads_dirty: Optional[bool] = None,
    ) -> None:
        if mesh_dirty:
            self._mesh_dirty = True
        self._wpm_grid_cache = None
        self._wpm_vbo_cache = None
        self._wpm_lines_cache = None
        self._release_wpm_vbos()
        if rebuild_minimap:
            self._minimap_dirty = True
        need_dood = rebuild_minimap if doodads_dirty is None else bool(doodads_dirty)
        if need_dood:
            self.mark_doodads_dirty()
        self.update()

    def set_doodads(
        self,
        doodads: List[PlacedDoodad],
        doodad_meta_map: Optional[Dict[str, Dict[str, str]]] = None,
        *,
        reset_pose_cache: bool = False,
    ) -> None:
        self._doodads = doodads
        if doodad_meta_map is not None:
            if reset_pose_cache or doodad_meta_map is not self._doodad_meta_map:
                self._doodad_meta_map = doodad_meta_map
                self._doodad_rest_pose_cache.clear()
        self.mark_doodads_dirty()
        self.update()

    def set_place_doodad_preview(self, did: str, variation: int, angle_deg: float, scale: float) -> None:
        self._place_doodad_preview = (did or "LTlt", max(0, int(variation)), float(angle_deg), float(scale))
        self.update()

    def set_doodad_place_mode(self, mode: str) -> None:
        self._doodad_place_mode = mode or "single"
        self.update()

    def set_placement_overlay(
        self,
        guide: Optional[List[Tuple[float, float]]] = None,
        points: Optional[List[Tuple[float, float]]] = None,
        closed: bool = False,
        label: str = "",
    ) -> None:
        self._placement_overlay_guide = list(guide) if guide else []
        self._placement_overlay_points = list(points) if points else []
        self._placement_overlay_closed = bool(closed)
        self._placement_overlay_label = str(label or "")
        self.update()

    def set_place_unit_preview(self, uid: str, player: int, angle_deg: float, scale: float) -> None:
        self._place_preview = (uid or "hfoo", int(player), float(angle_deg), float(scale))
        self._sync_anim_timer()
        self.update()

    def set_tool_state(
        self,
        tool: str,
        brush_radius: int,
        brush_shape: str,
        show_grid,
        show_pathing,
    ) -> None:
        g_lvl = int(show_grid) if isinstance(show_grid, int) and not isinstance(show_grid, bool) else (128 if show_grid else 0)
        p_mode = str(show_pathing) if isinstance(show_pathing, str) else ("basic" if show_pathing else "off")
        need_rebuild = (p_mode != self._pathing_mode) or ((tool == "flags") != (self._tool == "flags"))
        self._tool = tool
        self._brush_radius = max(1, int(brush_radius))
        self._brush_shape = brush_shape
        self._grid_level = g_lvl
        self._show_grid = g_lvl > 0
        self._pathing_mode = p_mode
        self._show_pathing = p_mode != "off"
        if need_rebuild:
            self._mesh_dirty = True
        self.update()

    def set_snap_units(self, snap_units: int) -> None:
        self._snap_units = max(0, int(snap_units))
        self.update()

    def set_hidden_scene_keys(self, hidden_keys: set[str]) -> None:
        new_h = set(hidden_keys)
        if new_h != self._hidden_scene_keys:
            self._hidden_scene_keys = new_h
            self._doodad_batch_dirty = True
            self._doodad_dirty_chunks = None
        self.update()

    def set_selection(
        self,
        unit_idx: Optional[int],
        region_idx: Optional[int],
        region_drag: Optional[Tuple[Tuple[float, float], Tuple[float, float]]] = None,
        doodad_idx: Optional[int] = None,
        unit_idxs: Optional[set[int]] = None,
        doodad_idxs: Optional[set[int]] = None,
    ) -> None:
        self._selected_unit_idx = unit_idx
        self._selected_doodad_idx = doodad_idx
        self._selected_unit_idxs = set(unit_idxs) if unit_idxs is not None else ({unit_idx} if unit_idx is not None else set())
        self._selected_doodad_idxs = set(doodad_idxs) if doodad_idxs is not None else ({doodad_idx} if doodad_idx is not None else set())
        # 普通点选/框选不再移出静态分块，直接叠加绿色选中光圈（零重建、0ms 响应）
        if self._doodad_batch_excluded and not (self._doodad_batch_excluded <= self._selected_doodad_idxs):
            stale = self._doodad_batch_excluded - self._selected_doodad_idxs
            self._doodad_batch_excluded &= self._selected_doodad_idxs
            self.mark_doodad_indices_dirty(stale)
        self._selected_region_idx = region_idx
        self._region_drag = region_drag
        self.update()

    def reset_camera(self) -> None:
        if self._w3e is None:
            return
        self._ensure_terrain_mesh()
        mx, my = self._w3e.grid_to_world((self._w3e.grid_w - 1) * 0.5, (self._w3e.grid_h - 1) * 0.5)
        mz = self.sample_ground_z((self._w3e.grid_w - 1) * 0.5, (self._w3e.grid_h - 1) * 0.5)
        self.cam.reset_to_we(mx, my, mz, distance=1850.0)
        self.update()

    def set_custom_tex_override(self, tile_code: str, img_path: Optional[str]) -> None:
        if img_path:
            self._custom_tex_overrides[tile_code] = img_path
        else:
            self._custom_tex_overrides.pop(tile_code, None)
        self.invalidate_terrain_textures()

    def invalidate_terrain_textures(self) -> None:
        self._gl_tex_cache.clear()
        self._gl_tex_meta.clear()
        self._mesh_dirty = True
        self._minimap_dirty = True
        self.update()

    def _resolve_blp_path(self, tex_key: str) -> Optional[str]:
        """优先从魔兽客户端 SLK (Terrain.slk / CliffTypes.slk) 动态解析贴图路径，兼容全部 100+ 原版图块与悬崖类型。"""
        if self._asset_loader is not None:
            if tex_key.startswith("__cliff__:"):
                cid = tex_key.split(":", 1)[1]
                cinfo = self._asset_loader.get_cliff_slk().get(cid)
                if cinfo and cinfo.get("tex"):
                    return cinfo["tex"]
                return _TILE_CODE_TO_BLP.get("__cliff__")
            t_slk = self._asset_loader.get_terrain_slk()
            if tex_key in t_slk:
                return t_slk[tex_key]
        return _TILE_CODE_TO_BLP.get(tex_key)

    @staticmethod
    def _classify_terrain_atlas(w: int, h: int) -> Tuple[bool, int, int]:
        """判定魔兽地表图集维度（支持标清 256/512 与高清 512x512/1024x512/2048x1024：恒定 4 行，2:1 为 8×4，1:1 为 4×4）。"""
        if h >= 256 and w >= 256 and h % 4 == 0:
            if w == h * 2:
                return (True, 8, 4)
            if w == h:
                return (True, 4, 4)
        return (False, 1, 1)

    def _probe_terrain_atlas_meta(self, tex_key: str) -> Tuple[bool, int, int]:
        """探测地表纹理是否为魔兽 16/32 格透明过渡图集（兼容标清与 2x/4x 高清图集：8x4 或 4x4）。"""
        if tex_key in self._gl_tex_meta:
            return self._gl_tex_meta[tex_key]
        if tex_key.startswith("__cliff__") or tex_key == "__water__":
            meta = (False, 1, 1)
            self._gl_tex_meta[tex_key] = meta
            return meta
        override_path = self._custom_tex_overrides.get(tex_key)
        if override_path:
            try:
                from pathlib import Path as _P
                from ..terrain_editor.mdx_renderer import decode_blp1
                p = _P(override_path)
                if p.is_file():
                    raw = p.read_bytes()
                    im = decode_blp1(raw) if raw[:4] == b"BLP1" else Image.open(p)
                    if im is not None:
                        w, h = im.size
                        meta = self._classify_terrain_atlas(w, h) if raw[:4] == b"BLP1" else (False, 1, 1)
                        self._gl_tex_meta[tex_key] = meta
                        return meta
            except Exception:
                pass
        blp_path = self._resolve_blp_path(tex_key)
        if blp_path and self._asset_loader is not None:
            raw_img = self._asset_loader.load_blp(blp_path)
            if raw_img is not None:
                w, h = raw_img.size
                meta = self._classify_terrain_atlas(w, h)
                self._gl_tex_meta[tex_key] = meta
                return meta
        meta = (False, 1, 1)
        self._gl_tex_meta[tex_key] = meta
        return meta

    # ── 魔兽原版 BLP1 地表与悬崖 GPU 纹理加载 ─────────────────────────────────
    def _get_terrain_gl_tex(self, tex_key: str, fallback_rgb: Tuple[int, int, int] = (92, 134, 62)) -> int:
        if tex_key in self._gl_tex_cache:
            return self._gl_tex_cache[tex_key]
        img_rgba: Optional[Image.Image] = None
        is_atlas = False
        atlas_cols, atlas_rows = 1, 1

        # 1. 优先使用项目内绑定的自定义纹理图（.blp/.png/.tga/.jpg）
        override_path = self._custom_tex_overrides.get(tex_key)
        if override_path:
            try:
                from pathlib import Path as _P
                from ..terrain_editor.mdx_renderer import decode_blp1
                p = _P(override_path)
                if p.is_file():
                    raw = p.read_bytes()
                    im = decode_blp1(raw) if raw[:4] == b"BLP1" else Image.open(p)
                    if im is not None:
                        img_rgba = im.convert("RGBA")
                        w, h = img_rgba.size
                        if raw[:4] == b"BLP1":
                            is_atlas, atlas_cols, atlas_rows = self._classify_terrain_atlas(w, h)
            except Exception:
                img_rgba = None

        blp_path = self._resolve_blp_path(tex_key)
        if img_rgba is None and blp_path and self._asset_loader is not None:
            raw_img = self._asset_loader.load_blp(blp_path)
            if raw_img is not None:
                img_rgba = raw_img.convert("RGBA")
                w, h = img_rgba.size
                if tex_key.startswith("__cliff__") or tex_key == "__water__":
                    if tex_key == "__cliff_rock__":
                        tpx = h // 4 if (h >= 256 and (w == h or w == h * 2)) else 64
                        img_rgba = img_rgba.crop((0, 0, tpx, tpx)) if (w >= 256 and h >= 256) else img_rgba
                    is_atlas, atlas_cols, atlas_rows = False, 1, 1
                else:
                    # 完整加载魔兽 8x4 / 4x4 RGBA 过渡图集（兼容 512x256 / 256x256 及 2x/4x 高清 1024x512 / 512x512）
                    is_atlas, atlas_cols, atlas_rows = self._classify_terrain_atlas(w, h)

        if img_rgba is None:
            # 兜底程序化纹理
            rng = np.random.default_rng(abs(hash(tex_key)) & 0xFFFFFFFF)
            noise = rng.uniform(0.86, 1.12, (64, 64, 1)).astype(np.float32)
            base = np.array(fallback_rgb, dtype=np.float32).reshape(1, 1, 3)
            rgb_arr = np.clip(base * noise, 0, 255).astype(np.uint8)
            a_arr = np.full((64, 64, 1), 255, dtype=np.uint8)
            img_rgba = Image.fromarray(np.concatenate([rgb_arr, a_arr], axis=-1), "RGBA")
            is_atlas, atlas_cols, atlas_rows = False, 1, 1

        tw, th = img_rgba.size
        self._gl_tex_meta[tex_key] = (is_atlas, atlas_cols, atlas_rows)
        tid = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        wrap_mode = GL.GL_CLAMP_TO_EDGE if is_atlas else GL.GL_REPEAT
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, wrap_mode)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, wrap_mode)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, img_rgba.tobytes())
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        self._gl_tex_cache[tex_key] = tid
        return tid

    def _get_cliff_mdx(self, code: str, model_dir: str = "Cliffs", var: int = 0) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
        key = f"{model_dir}|{code}|{var}"
        if key in self._cliff_mdx_cache:
            return self._cliff_mdx_cache[key]
        if self._asset_loader is None:
            return None
        raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\{model_dir}\{model_dir}{code}{var}.mdx")
        if not raw and var != 0:
            raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\{model_dir}\{model_dir}{code}0.mdx")
        if not raw and model_dir != "Cliffs":
            raw = self._asset_loader.read_asset_bytes(rf"Doodads\Terrain\Cliffs\Cliffs{code}0.mdx")
        parsed = _parse_cliff_mdx_raw(raw) if raw else None
        self._cliff_mdx_cache[key] = parsed
        return parsed

    def _build_cliff_mdx_batch(
        self,
        cell_cliff: np.ndarray,
        layer: np.ndarray,
        gh_arr: np.ndarray,
        C_grid: np.ndarray,
        N_grid: np.ndarray,
        w3e: W3eMap,
    ) -> Tuple[Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]], np.ndarray]:
        """按悬崖类型分批构建原版 CliffsXXXX{var}.mdx（支持 CLdi/CLgr 及全部图块集 CliffTypes.slk 贴图与变体）。"""
        fallback_mask = np.zeros_like(cell_cliff, dtype=bool)
        ys_m, xs_m = np.nonzero(cell_cliff)
        if len(ys_m) == 0:
            return {}, fallback_mask
        cliff_type_arr = ((np.asarray(w3e.cliff_and_layers, dtype=np.uint8) >> 4) & 0x0F).reshape(w3e.grid_h, w3e.grid_w)
        cliff_var_arr = ((np.asarray(w3e.details, dtype=np.uint8) >> 5) & 0x07).reshape(w3e.grid_h, w3e.grid_w)
        cliff_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}

        grouped: Dict[str, Tuple[List[np.ndarray], List[np.ndarray], List[np.ndarray], List[np.ndarray]]] = {}

        for gy, gx in zip(ys_m.tolist(), xs_m.tolist()):
            l_bl = int(layer[gy, gx])
            l_tl = int(layer[gy + 1, gx])
            l_tr = int(layer[gy + 1, gx + 1])
            l_br = int(layer[gy, gx + 1])
            l_min = min(l_bl, l_tl, l_tr, l_br)
            l_max = max(l_bl, l_tl, l_tr, l_br)
            span = l_max - l_min
            if span <= 0:
                continue

            n_cliffs = len(w3e.cliff_tiles)
            # 优先从抬高侧角点解析本悬崖格的真实悬崖类型（避免底边悬崖因左下角在低地 ct=15 而错误回退为 0 号悬崖）
            corners_info = (
                (l_bl, int(cliff_type_arr[gy, gx])),
                (l_tl, int(cliff_type_arr[gy + 1, gx])),
                (l_tr, int(cliff_type_arr[gy + 1, gx + 1])),
                (l_br, int(cliff_type_arr[gy, gx + 1])),
            )
            ct = -1
            for lv_c, ct_c in corners_info:
                if lv_c == l_max and ct_c < n_cliffs:
                    ct = ct_c
                    break
            if ct < 0:
                for _lv_c, ct_c in corners_info:
                    if ct_c < n_cliffs:
                        ct = ct_c
                        break
            if ct < 0:
                ct = 0
            cid = w3e.cliff_tiles[ct] if w3e.cliff_tiles else "CLdi"
            mdir = cliff_slk.get(cid, {}).get("model_dir", "Cliffs")
            cvar = int(cliff_var_arr[gy, gx]) % 3

            h_bl = (float(gh_arr[gy, gx]) - 8192.0) * 0.25
            h_br = (float(gh_arr[gy, gx + 1]) - 8192.0) * 0.25
            h_tl = (float(gh_arr[gy + 1, gx]) - 8192.0) * 0.25
            h_tr = (float(gh_arr[gy + 1, gx + 1]) - 8192.0) * 0.25
            # 逐顶点双线性采样 C_grid 与 N_grid（边界黑幕丝滑斜切 + 崖顶/崖底水平接缝法线对齐地表，彻底消除明暗棋盘格缝）
            c_bl = C_grid[gy, gx]
            c_br = C_grid[gy, gx + 1]
            c_tl = C_grid[gy + 1, gx]
            c_tr = C_grid[gy + 1, gx + 1]
            n_bl = N_grid[gy, gx]
            n_br = N_grid[gy, gx + 1]
            n_tl = N_grid[gy + 1, gx]
            n_tr = N_grid[gy + 1, gx + 1]

            used_c = (
                min(2, l_bl - l_min),
                min(2, l_tl - l_min),
                min(2, l_tr - l_min),
                min(2, l_br - l_min),
            )
            code = "".join(chr(65 + c) for c in used_c)
            mesh = self._get_cliff_mdx(code, mdir, cvar)
            if mesh is None:
                used_c = (
                    1 if l_bl > l_min else 0,
                    1 if l_tl > l_min else 0,
                    1 if l_tr > l_min else 0,
                    1 if l_br > l_min else 0,
                )
                code = "".join(chr(65 + c) for c in used_c)
                mesh = self._get_cliff_mdx(code, mdir, 0)
            if mesh is None:
                fallback_mask[gy, gx] = True
                continue

            mv, mn, muv = mesh
            u = np.clip((mv[:, 0] + 128.0) / 128.0, 0.0, 1.0)
            v = np.clip(mv[:, 1] / 128.0, 0.0, 1.0)
            gh_off = (h_bl * (1.0 - u) + h_br * u) * (1.0 - v) + (h_tl * (1.0 - u) + h_tr * u) * v
            z_base = (l_min - 2.0) * 128.0

            # 严格对齐魔兽3 原版引擎：CliffsXXXX{var}.mdx 仅取 A/B/C (0/1/2 层) + z_base + gh_off
            wv = np.empty_like(mv)
            wv[:, 0] = mv[:, 0] + (w3e.center_x + (gx + 1) * 128.0)
            wv[:, 1] = mv[:, 1] + (w3e.center_y + gy * 128.0)
            wv[:, 2] = mv[:, 2] + z_base + gh_off
            u_c = u[:, None]
            v_c = v[:, None]
            wc = (
                (c_bl * (1.0 - u_c) + c_br * u_c) * (1.0 - v_c)
                + (c_tl * (1.0 - u_c) + c_tr * u_c) * v_c
            ).astype(np.float32)

            # 对齐 WE 悬崖顶/底平接缝法线：位于层平面 (z≈0/128/256) 或网格四边上的水平顶点使用地表法线 N_grid，中间岩壁保留原版立体法线
            g_nrm = (
                (n_bl * (1.0 - u_c) + n_br * u_c) * (1.0 - v_c)
                + (n_tl * (1.0 - u_c) + n_tr * u_c) * v_c
            )
            z_mod = np.abs(mv[:, 2] - np.rint(mv[:, 2] / 128.0) * 128.0)
            on_flat = (z_mod < 3.5) | (mn[:, 2] > 0.80)
            wn = np.where(on_flat[:, None], g_nrm, mn).astype(np.float32)

            bkey = f"__cliff__:{cid}"
            if bkey not in grouped:
                grouped[bkey] = ([], [], [], [])
            grouped[bkey][0].append(wv)
            grouped[bkey][1].append(wn)
            grouped[bkey][2].append(muv)
            grouped[bkey][3].append(wc)

        out: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        for bkey, (vl, nl, uvl, cl) in grouped.items():
            if vl:
                out[bkey] = (
                    np.ascontiguousarray(np.concatenate(vl, axis=0), dtype=np.float32),
                    np.ascontiguousarray(np.concatenate(nl, axis=0), dtype=np.float32),
                    np.ascontiguousarray(np.concatenate(uvl, axis=0), dtype=np.float32),
                    np.ascontiguousarray(np.concatenate(cl, axis=0), dtype=np.float32),
                )
        return out, fallback_mask
    def _ensure_terrain_mesh(self) -> None:
        if not self._mesh_dirty or self._w3e is None:
            return
        w3e = self._w3e
        gw, gh = w3e.grid_w, w3e.grid_h
        self._gw, self._gh = gw, gh

        gh_arr = np.asarray(w3e.ground_heights, dtype=np.float32).reshape(gh, gw)
        layer = (np.asarray(w3e.cliff_and_layers, dtype=np.uint8) & 0x0F).reshape(gh, gw)
        ft = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(gh, gw)
        tex_idx = ft & 0x0F
        has_ramp = (ft & 0x10) != 0
        has_blight = (ft & 0x20) != 0
        has_water = (ft & 0x40) != 0
        has_bound = (ft & 0x80) != 0

        # 魔兽3 原版 2 格深斜坡中间顶点抬升半层 (+64)：自身带 0x10 且一侧邻点为 (layer+1)*、对侧邻点为 (layer)*
        ramp_pad = np.pad(has_ramp, 1, mode="constant", constant_values=False)
        lay_pad = np.pad(layer.astype(np.int16), 1, mode="edge")
        l_cur = layer.astype(np.int16)
        mid_h1 = has_ramp & ramp_pad[1:-1, :-2] & ramp_pad[1:-1, 2:] & (lay_pad[1:-1, :-2] == l_cur + 1) & (lay_pad[1:-1, 2:] == l_cur)
        mid_h2 = has_ramp & ramp_pad[1:-1, :-2] & ramp_pad[1:-1, 2:] & (lay_pad[1:-1, 2:] == l_cur + 1) & (lay_pad[1:-1, :-2] == l_cur)
        mid_v1 = has_ramp & ramp_pad[:-2, 1:-1] & ramp_pad[2:, 1:-1] & (lay_pad[:-2, 1:-1] == l_cur + 1) & (lay_pad[2:, 1:-1] == l_cur)
        mid_v2 = has_ramp & ramp_pad[:-2, 1:-1] & ramp_pad[2:, 1:-1] & (lay_pad[2:, 1:-1] == l_cur + 1) & (lay_pad[:-2, 1:-1] == l_cur)
        ramp_mid_lift = np.where(mid_h1 | mid_h2 | mid_v1 | mid_v2, 64.0, 0.0).astype(np.float32)

        Z = (gh_arr - 8192.0) * 0.25 + (layer.astype(np.float32) - 2.0) * 128.0 + ramp_mid_lift
        self._Z_grid = Z
        self._release_terrain_vbos()
        self._grid_512_verts = None
        self._grid_128_verts = None
        self._grid_64_cache = None
        self._grid_32_cache = None

        xy_key = (gw, gh, float(w3e.center_x), float(w3e.center_y))
        xy_cache = getattr(self, "_xy_grid_cache", None)
        if xy_cache is not None and xy_cache[0] == xy_key:
            xs, ys, XX, YY = xy_cache[1], xy_cache[2], xy_cache[3], xy_cache[4]
        else:
            xs = w3e.center_x + np.arange(gw, dtype=np.float32) * 128.0
            ys = w3e.center_y + np.arange(gh, dtype=np.float32) * 128.0
            XX, YY = np.meshgrid(xs, ys)
            self._xy_grid_cache = (xy_key, xs, ys, XX, YY)

        # 平滑顶点法线（严格对齐 WE：仅对地形起伏与斜坡过渡求导，绝不混入陡崖阶跃）
        Z_gh = (gh_arr - 8192.0) * 0.25 + ramp_mid_lift
        dzdx = np.zeros_like(Z_gh)
        dzdy = np.zeros_like(Z_gh)
        dzdx[:, 1:-1] = (Z_gh[:, 2:] - Z_gh[:, :-2]) / 256.0
        dzdy[1:-1, :] = (Z_gh[2:, :] - Z_gh[:-2, :]) / 256.0
        nx, ny, nz = -dzdx, -dzdy, np.ones_like(Z_gh)
        inv_l = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-6)
        N_grid = np.stack([nx * inv_l, ny * inv_l, nz * inv_l], axis=-1).astype(np.float32)

        # 顶点调制色（保持纯白不压黑悬崖，叠加魔兽3 地图边界黑幕平滑渐变：w3i.ini 镜头范围 + 0x4000 边缘位 + 0x80 用户黑幕位）
        C_grid = np.ones((gh, gw, 3), dtype=np.float32)
        wr_all = np.asarray(w3e.water_raws, dtype=np.uint16).reshape(gh, gw)
        map_edge = (wr_all & 0x4000) != 0
        bnd_fade = self._compute_boundary_fade(XX, YY, has_bound | map_edge, w3e)
        C_grid *= bnd_fade[..., None]

        # 判定每个格（(gh-1) x (gw-1)）的悬崖状态与纹理归属
        l00 = layer[:-1, :-1]
        l10 = layer[:-1, 1:]
        l01 = layer[1:, :-1]
        l11 = layer[1:, 1:]
        l_min = np.minimum(np.minimum(l00, l10), np.minimum(l01, l11))
        l_max = np.maximum(np.maximum(l00, l10), np.maximum(l01, l11))
        # 对齐魔兽3 WE 斜坡判定：严格跨 1 层直边无水悬崖、四角带斜坡位、且沿悬崖方向至少 2 格宽
        cell_water_any = has_water[:-1, :-1] | has_water[:-1, 1:] | has_water[1:, :-1] | has_water[1:, 1:]
        all4_ramp = has_ramp[:-1, :-1] & has_ramp[:-1, 1:] & has_ramp[1:, :-1] & has_ramp[1:, 1:]
        is_h1 = ((l_max - l_min) == 1) & (l00 == l10) & (l01 == l11) & (l00 != l01) & all4_ramp & (~cell_water_any)
        is_v1 = ((l_max - l_min) == 1) & (l00 == l01) & (l10 == l11) & (l00 != l10) & all4_ramp & (~cell_water_any)
        ph = np.pad(is_h1, ((0, 0), (1, 1)), mode="constant", constant_values=False)
        pv = np.pad(is_v1, ((1, 1), (0, 0)), mode="constant", constant_values=False)
        cell_ramp = (is_h1 & (ph[:, :-2] | ph[:, 2:])) | (is_v1 & (pv[:-2, :] | pv[2:, :]))
        cell_cliff = (l_min != l_max) & (~cell_ramp)
        cell_blight = has_blight[:-1, :-1] & (~cell_cliff)

        if self._pathing_mode != "off":
            l_pad = np.pad(layer, 1, mode="edge")
            cliff_v = (
                (layer != l_pad[:-2, 1:-1])
                | (layer != l_pad[2:, 1:-1])
                | (layer != l_pad[1:-1, :-2])
                | (layer != l_pad[1:-1, 2:])
            ) & (~has_ramp)
            deep_w = has_water & (layer == 0)
            shallow_w = has_water & (layer > 0)
            unwalk = cliff_v | has_bound | deep_w
            if self._pathing_mode == "buildable":
                # 可建造坡度分析：检测相邻起伏高度差（魔兽不可建造坡度阈值约 > 64 单位/格）
                z_pad = np.pad(Z_gh, 1, mode="edge")
                steep_slope = (
                    (np.abs(Z_gh - z_pad[:-2, 1:-1]) > 42.0)
                    | (np.abs(Z_gh - z_pad[2:, 1:-1]) > 42.0)
                    | (np.abs(Z_gh - z_pad[1:-1, :-2]) > 42.0)
                    | (np.abs(Z_gh - z_pad[1:-1, 2:]) > 42.0)
                )
                buildable = (~unwalk) & (~shallow_w) & (~has_ramp) & (~steep_slope)
                C_grid = np.where(buildable[..., None], np.array([0.38, 0.92, 0.45], dtype=np.float32), C_grid)
                C_grid = np.where((steep_slope & (~unwalk) & (~shallow_w))[..., None], np.array([0.98, 0.80, 0.22], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.75, 0.35, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.25, 0.25], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.95, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "walk_only":
                # 纯地面行走通道分析：绿色可走、青色斜坡打通、浅蓝浅水涉水、鲜红禁走（悬崖/深水/边界）
                walkable_g = (~unwalk) & (~shallow_w) & (~has_ramp)
                C_grid = np.where(walkable_g[..., None], np.array([0.34, 0.90, 0.46], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.38, 0.78, 0.98], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.22, 0.22], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "fly_only":
                # 纯空中飞行通道分析：仅地图边界黑幕与手刷禁飞 (0x04) 阻挡，其余全图绿色可飞
                fly_ok = ~has_bound
                C_grid = np.where(fly_ok[..., None], np.array([0.30, 0.88, 0.62], dtype=np.float32), C_grid)
                C_grid = np.where(has_bound[..., None], np.array([0.95, 0.20, 0.45], dtype=np.float32), C_grid)
            elif self._pathing_mode == "water_nav":
                # 水域与两栖导航分析：深蓝深水(船只)、青蓝浅水(涉水/两栖)、灰绿陆地、红悬崖边界
                land_ok = (~has_water) & (~cliff_v) & (~has_bound)
                C_grid = np.where(land_ok[..., None], np.array([0.52, 0.74, 0.48], dtype=np.float32), C_grid)
                C_grid = np.where(shallow_w[..., None], np.array([0.24, 0.86, 0.96], dtype=np.float32), C_grid)
                C_grid = np.where(deep_w[..., None], np.array([0.16, 0.42, 0.98], dtype=np.float32), C_grid)
                C_grid = np.where((cliff_v | has_bound)[..., None], np.array([0.95, 0.25, 0.25], dtype=np.float32), C_grid)
            elif self._pathing_mode == "slope_heat":
                # 高地层级与坡度热力分析：按悬崖层高梯度着色 + 陡坡橙红预警
                z_pad = np.pad(Z_gh, 1, mode="edge")
                dz = np.maximum.reduce([
                    np.abs(Z_gh - z_pad[:-2, 1:-1]),
                    np.abs(Z_gh - z_pad[2:, 1:-1]),
                    np.abs(Z_gh - z_pad[1:-1, :-2]),
                    np.abs(Z_gh - z_pad[1:-1, 2:]),
                ])
                l_norm = np.clip((layer.astype(np.float32) - 1.0) / 5.0, 0.0, 1.0)
                heat_r = np.clip(0.18 + 0.78 * l_norm, 0.0, 1.0)
                heat_g = np.clip(0.76 - 0.42 * np.abs(l_norm - 0.45), 0.0, 1.0)
                heat_b = np.clip(0.92 - 0.78 * l_norm, 0.0, 1.0)
                C_grid = np.stack([heat_r, heat_g, heat_b], axis=-1).astype(np.float32)
                C_grid = np.where((dz > 42.0)[..., None], np.array([0.98, 0.62, 0.14], dtype=np.float32), C_grid)
                C_grid = np.where(cliff_v[..., None], np.array([0.96, 0.18, 0.26], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
            elif self._pathing_mode == "blight_bound":
                # 荒芜 / 边界 / 斜坡专项检查
                C_grid = np.where(has_blight[..., None], np.array([0.68, 0.30, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where((has_ramp & (~has_bound))[..., None], np.array([0.22, 0.96, 1.0], dtype=np.float32), C_grid)
                C_grid = np.where(has_bound[..., None], np.array([0.96, 0.14, 0.34], dtype=np.float32), C_grid)
            else:
                C_grid = np.where(shallow_w[..., None], np.array([0.75, 0.35, 0.95], dtype=np.float32), C_grid)
                C_grid = np.where(unwalk[..., None], np.array([1.0, 0.25, 0.25], dtype=np.float32), C_grid)
                C_grid = np.where(has_ramp[..., None], np.array([0.22, 0.95, 1.0], dtype=np.float32), C_grid)
        elif self._tool == "flags":
            # 坡道工具模式下青色高亮无黑幕覆盖的已铺设斜坡，绝不冲掉边界黑幕 (0x80)
            C_grid = np.where((has_ramp & (~has_bound))[..., None], np.array([0.35, 0.96, 1.0], dtype=np.float32), C_grid)

        # ── 魔兽3 悬崖关联顶点地表覆写（严格读取 CliffTypes.slk: groundTile，即使已被移出 ground_tiles 槽位仍按原版引擎渲染）──
        render_tiles = list(w3e.ground_tiles)
        eff_tex = tex_idx.copy()
        if np.any(cell_cliff):
            cliff_type_arr = ((np.asarray(w3e.cliff_and_layers, dtype=np.uint8) >> 4) & 0x0F).reshape(gh, gw)
            cliff_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
            cliff_ground_map: Dict[int, int] = {}
            for ci, ccode in enumerate(w3e.cliff_tiles):
                gt_code = cliff_slk.get(ccode, {}).get("ground_tile", "")
                gt_idx = 0
                if gt_code:
                    if gt_code not in render_tiles:
                        render_tiles.append(gt_code)
                    gt_idx = render_tiles.index(gt_code)
                elif ccode.endswith("gr") or ccode == "CLgr":
                    for gi, gcode in enumerate(render_tiles):
                        if gcode.endswith("grs") or gcode == "Lgrs":
                            gt_idx = gi
                            break
                cliff_ground_map[ci] = gt_idx
            # 标记所有接触悬崖格的顶点（含四角），并按悬崖格抬高侧真实悬崖类型传播到未设置(15)的山脚顶点
            n_cliffs = len(w3e.cliff_tiles)
            cliff_touch = np.zeros((gh, gw), dtype=bool)
            inferred_ct = np.full((gh, gw), -1, dtype=np.int16)
            ys_cc, xs_cc = np.nonzero(cell_cliff)
            for cy_i, cx_i in zip(ys_cc.tolist(), xs_cc.tolist()):
                l00, l01 = int(layer[cy_i, cx_i]), int(layer[cy_i + 1, cx_i])
                l11, l10 = int(layer[cy_i + 1, cx_i + 1]), int(layer[cy_i, cx_i + 1])
                lmx = max(l00, l01, l11, l10)
                cinfo = (
                    (cy_i, cx_i, l00, int(cliff_type_arr[cy_i, cx_i])),
                    (cy_i + 1, cx_i, l01, int(cliff_type_arr[cy_i + 1, cx_i])),
                    (cy_i + 1, cx_i + 1, l11, int(cliff_type_arr[cy_i + 1, cx_i + 1])),
                    (cy_i, cx_i + 1, l10, int(cliff_type_arr[cy_i, cx_i + 1])),
                )
                cell_ct = -1
                for _vy, _vx, lv_c, ct_c in cinfo:
                    if lv_c == lmx and ct_c < n_cliffs:
                        cell_ct = ct_c
                        break
                if cell_ct < 0:
                    for _vy, _vx, _lv_c, ct_c in cinfo:
                        if ct_c < n_cliffs:
                            cell_ct = ct_c
                            break
                if cell_ct < 0:
                    cell_ct = 0
                for vy, vx, _lv_c, _ct_c in cinfo:
                    cliff_touch[vy, vx] = True
                    if inferred_ct[vy, vx] < 0:
                        inferred_ct[vy, vx] = cell_ct

            ys_ct, xs_ct = np.nonzero(cliff_touch)
            for vy, vx in zip(ys_ct.tolist(), xs_ct.tolist()):
                ct = int(cliff_type_arr[vy, vx])
                if ct >= n_cliffs:
                    ct = int(inferred_ct[vy, vx]) if inferred_ct[vy, vx] >= 0 else 0
                eff_tex[vy, vx] = cliff_ground_map.get(ct, 0)

        # 构建单元格四角数组 (H-1, W-1, 3)
        P00 = np.stack([XX[:-1, :-1], YY[:-1, :-1], Z[:-1, :-1]], axis=-1)
        P10 = np.stack([XX[:-1, 1:], YY[:-1, 1:], Z[:-1, 1:]], axis=-1)
        P01 = np.stack([XX[1:, :-1], YY[1:, :-1], Z[1:, :-1]], axis=-1)
        P11 = np.stack([XX[1:, 1:], YY[1:, 1:], Z[1:, 1:]], axis=-1)

        N00, N10, N01, N11 = N_grid[:-1, :-1], N_grid[:-1, 1:], N_grid[1:, :-1], N_grid[1:, 1:]
        C00, C10, C01, C11 = C_grid[:-1, :-1], C_grid[:-1, 1:], C_grid[1:, :-1], C_grid[1:, 1:]

        # 每格 1x1 UV 映射到单块平铺纹理
        uv_quad = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float32)

        def _pack_mask(mask: np.ndarray, shade_scale: float = 1.0, uv_v_scale: float = 1.0) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
            ys_m, xs_m = np.nonzero(mask)
            cnt = len(ys_m)
            if cnt == 0:
                return None
            p00, p10, p01, p11 = P00[ys_m, xs_m], P10[ys_m, xs_m], P01[ys_m, xs_m], P11[ys_m, xs_m]
            n00, n10, n01, n11 = N00[ys_m, xs_m], N10[ys_m, xs_m], N01[ys_m, xs_m], N11[ys_m, xs_m]
            c00, c10, c01, c11 = C00[ys_m, xs_m], C10[ys_m, xs_m], C01[ys_m, xs_m], C11[ys_m, xs_m]
            verts = np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3).astype(np.float32)
            norms = np.stack([n00, n10, n11, n00, n11, n01], axis=1).reshape(-1, 3).astype(np.float32)
            cols = np.stack([c00, c10, c11, c00, c11, c01], axis=1).reshape(-1, 3).astype(np.float32)
            if shade_scale != 1.0:
                cols = np.clip(cols * shade_scale, 0.0, 1.0)
            uv = np.tile(uv_quad, (cnt, 1))
            if uv_v_scale != 1.0:
                uv[:, 1] *= uv_v_scale
            return (
                np.ascontiguousarray(verts, dtype=np.float32),
                np.ascontiguousarray(norms, dtype=np.float32),
                np.ascontiguousarray(uv, dtype=np.float32),
                np.ascontiguousarray(cols, dtype=np.float32),
            )

        def _pack_atlas_cells(
            ys_m: np.ndarray,
            xs_m: np.ndarray,
            sub_col: np.ndarray,
            sub_row: np.ndarray,
            is_atlas: bool,
            atlas_cols: int,
            atlas_rows: int,
        ) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
            cnt = len(ys_m)
            if cnt == 0:
                return None
            p00, p10, p01, p11 = P00[ys_m, xs_m], P10[ys_m, xs_m], P01[ys_m, xs_m], P11[ys_m, xs_m]
            n00, n10, n01, n11 = N00[ys_m, xs_m], N10[ys_m, xs_m], N01[ys_m, xs_m], N11[ys_m, xs_m]
            c00, c10, c01, c11 = C00[ys_m, xs_m], C10[ys_m, xs_m], C01[ys_m, xs_m], C11[ys_m, xs_m]
            verts = np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3).astype(np.float32)
            norms = np.stack([n00, n10, n11, n00, n11, n01], axis=1).reshape(-1, 3).astype(np.float32)
            cols = np.stack([c00, c10, c11, c00, c11, c01], axis=1).reshape(-1, 3).astype(np.float32)
            if is_atlas:
                # 魔兽 BLP 图集坐标系：v=0 在图像顶部(TL/TR)，v=1 在图像底部(BL/BR)；微缩 0.015 防双线性渗边
                eps = 0.015
                u0 = (sub_col.astype(np.float32) + eps) / float(atlas_cols)
                u1 = (sub_col.astype(np.float32) + 1.0 - eps) / float(atlas_cols)
                v0 = (sub_row.astype(np.float32) + eps) / float(atlas_rows)
                v1 = (sub_row.astype(np.float32) + 1.0 - eps) / float(atlas_rows)
                # 顶点顺序：P00(BL), P10(BR), P11(TR), P00(BL), P11(TR), P01(TL)
                uv = np.stack(
                    [
                        np.stack([u0, v1], axis=-1),
                        np.stack([u1, v1], axis=-1),
                        np.stack([u1, v0], axis=-1),
                        np.stack([u0, v1], axis=-1),
                        np.stack([u1, v0], axis=-1),
                        np.stack([u0, v0], axis=-1),
                    ],
                    axis=1,
                ).reshape(-1, 2).astype(np.float32)
            else:
                uv = np.tile(uv_quad, (cnt, 1))
            return (
                np.ascontiguousarray(verts, dtype=np.float32),
                np.ascontiguousarray(norms, dtype=np.float32),
                np.ascontiguousarray(uv, dtype=np.float32),
                np.ascontiguousarray(cols, dtype=np.float32),
            )

        batches: Dict[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
        overlays: List[Tuple[str, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]] = []

        # 1. 按悬崖类型分批绘制原版 CliffsXXXX{var}.mdx（支持 CLdi/CLgr 及全部图块集悬崖贴图）
        cliff_batches, cliff_fb_mask = self._build_cliff_mdx_batch(cell_cliff, layer, gh_arr, C_grid, N_grid, w3e)
        for cb_key, cb_pack in cliff_batches.items():
            batches[cb_key] = cb_pack
        if np.any(cliff_fb_mask):
            rock_fb = _pack_mask(cliff_fb_mask, shade_scale=0.86, uv_v_scale=1.5)
            if rock_fb is not None:
                batches["__cliff_rock__"] = rock_fb
        elif not cliff_batches:
            rock_fb = _pack_mask(cell_cliff, shade_scale=0.86, uv_v_scale=1.5)
            if rock_fb is not None:
                batches["__cliff_rock__"] = rock_fb

        # 2. 魔兽原版 4 角 16 格透明混合地表（基底层 + 按 tileset 优先级升序透明叠加过渡层）
        normal_mask = ~cell_cliff
        t_bl = eff_tex[:-1, :-1]
        t_br = eff_tex[:-1, 1:]
        t_tl = eff_tex[1:, :-1]
        t_tr = eff_tex[1:, 1:]
        t_min = np.minimum(np.minimum(t_bl, t_br), np.minimum(t_tl, t_tr))
        var_grid = (np.asarray(w3e.details, dtype=np.uint8) & 0x1F).reshape(gh, gw)[:-1, :-1]

        # 预查各纹理图集维度（含悬崖关联地表 render_tiles）
        for ti, code in enumerate(render_tiles):
            is_atlas, a_cols, a_rows = self._probe_terrain_atlas_meta(code)
            # 2a. 基底层：凡是该纹理为本格四角最低优先级（t_min == ti）的格，按 w3e.details 真实变体号铺底
            base_m = normal_mask & (t_min == ti)
            ys_b, xs_b = np.nonzero(base_m)
            if len(ys_b) > 0:
                if is_atlas and a_cols >= 8:
                    v_idx = var_grid[ys_b, xs_b].astype(np.int32)
                    # War3 512x256 图集变体映射：0 -> (0,0) 主草块，16 -> (3,3)，1..15 -> 右侧 4x4 变体区
                    sc = np.where(v_idx == 0, 0, np.where(v_idx == 16, 3, 4 + ((v_idx - 1) & 3)))
                    sr = np.where(v_idx == 0, 0, np.where(v_idx == 16, 3, ((v_idx - 1) >> 2) & 3))
                else:
                    sc = np.zeros_like(xs_b)
                    sr = np.zeros_like(ys_b)
                bpack = _pack_atlas_cells(ys_b, xs_b, sc, sr, is_atlas, a_cols, a_rows)
                if bpack is not None:
                    batches[code] = bpack

            # 2b. 透明过渡叠加层：四角中至少有一角是 ti 且 t_min < ti 的格，按 4-bit 掩码选取 1..15 号透明过渡子块
            ov_m = normal_mask & (t_min < ti) & ((t_bl == ti) | (t_br == ti) | (t_tl == ti) | (t_tr == ti))
            ys_o, xs_o = np.nonzero(ov_m)
            if len(ys_o) > 0:
                m_tl = (t_tl[ys_o, xs_o] == ti).astype(np.int32)
                m_tr = (t_tr[ys_o, xs_o] == ti).astype(np.int32)
                m_bl = (t_bl[ys_o, xs_o] == ti).astype(np.int32)
                m_br = (t_br[ys_o, xs_o] == ti).astype(np.int32)
                bitmask = (m_tl << 3) | (m_tr << 2) | (m_bl << 1) | m_br
                # 魔兽 BLP 16 格标准排列：row = mask // 4, col = mask % 4
                sr = bitmask >> 2
                sc = bitmask & 3
                opack = _pack_atlas_cells(ys_o, xs_o, sc, sr, is_atlas, a_cols, a_rows)
                if opack is not None:
                    overlays.append((code, opack))

        # 3. 荒芜之地（Blight）作为最高优先级透明过渡层叠加
        b_bl = has_blight[:-1, :-1]
        b_br = has_blight[:-1, 1:]
        b_tl = has_blight[1:, :-1]
        b_tr = has_blight[1:, 1:]
        blight_any = normal_mask & (b_bl | b_br | b_tl | b_tr)
        ys_bl, xs_bl = np.nonzero(blight_any)
        if len(ys_bl) > 0:
            is_ba, ba_c, ba_r = self._probe_terrain_atlas_meta("__blight__")
            bitmask = (
                (b_tl[ys_bl, xs_bl].astype(np.int32) << 3)
                | (b_tr[ys_bl, xs_bl].astype(np.int32) << 2)
                | (b_bl[ys_bl, xs_bl].astype(np.int32) << 1)
                | b_br[ys_bl, xs_bl].astype(np.int32)
            )
            sr = np.where(bitmask == 15, 0, bitmask >> 2)
            sc = np.where(bitmask == 15, 0, bitmask & 3)
            bl_pack = _pack_atlas_cells(ys_bl, xs_bl, sc, sr, is_ba, ba_c, ba_r)
            if bl_pack is not None:
                overlays.append(("__blight__", bl_pack))

        self._terr_batches = batches
        self._terr_overlay_batches = overlays

        # 4. 魔兽原版 4x4 阴影贴图（缓存已加载的 war3map.shd，避免画笔拖拽每帧重读磁盘）
        if not self._show_pathing:
            if not getattr(self, "_shd_cache_loaded", False):
                self._shd_cached_rgba = self._load_war3_shd_rgba(w3e)
                self._shd_cache_loaded = True
            self._shadow_img_rgba = self._shd_cached_rgba
            if self._shadow_img_rgba is not None:
                ys_n, xs_n = np.nonzero(normal_mask)
                if len(ys_n) > 0:
                    p00, p10, p01, p11 = P00[ys_n, xs_n], P10[ys_n, xs_n], P01[ys_n, xs_n], P11[ys_n, xs_n]
                    sv = np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3).astype(np.float32)
                    inv_cw = 1.0 / max(1.0, float(gw - 1))
                    inv_ch = 1.0 / max(1.0, float(gh - 1))
                    u0 = xs_n.astype(np.float32) * inv_cw
                    u1 = (xs_n + 1).astype(np.float32) * inv_cw
                    v0 = ys_n.astype(np.float32) * inv_ch
                    v1 = (ys_n + 1).astype(np.float32) * inv_ch
                    suv = np.stack(
                        [
                            np.stack([u0, v0], axis=-1),
                            np.stack([u1, v0], axis=-1),
                            np.stack([u1, v1], axis=-1),
                            np.stack([u0, v0], axis=-1),
                            np.stack([u1, v1], axis=-1),
                            np.stack([u0, v1], axis=-1),
                        ],
                        axis=1,
                    ).reshape(-1, 2).astype(np.float32)
                    self._shadow_overlay_batch = (
                        np.ascontiguousarray(sv, dtype=np.float32),
                        np.ascontiguousarray(suv, dtype=np.float32),
                    )
                else:
                    self._shadow_overlay_batch = None
            else:
                self._shadow_overlay_batch = None
        else:
            self._shadow_overlay_batch = None

        # 水面网格（严格读取 Water.slk 对应图块集的水位偏移、岸边渐隐色、深浅水色与平铺密度）
        if np.any(has_water):
            ts_char = (w3e.tileset.decode("ascii", errors="ignore") if isinstance(w3e.tileset, (bytes, bytearray)) else str(w3e.tileset or "L"))[:1].upper()
            w_slk = (self._asset_loader.get_water_slk() if self._asset_loader is not None else {}).get(ts_char, {})
            w_height_off = float(w_slk.get("height_off", -89.6))
            w_cells = float(w_slk.get("cells", 2.0))
            w_uv_step = 1.0 / max(1.0, w_cells)
            smin = w_slk.get("smin", (1.0, 1.0, 1.0, 10.0 / 255.0))
            smax = w_slk.get("smax", (92.0 / 255.0, 108.0 / 255.0, 196.0 / 255.0, 165.0 / 255.0))
            dmax = w_slk.get("dmax", (62.0 / 255.0, 78.0 / 255.0, 192.0 / 255.0, 245.0 / 255.0))

            wr_raw = np.asarray(w3e.water_raws, dtype=np.uint16).reshape(gh, gw) & 0x3FFF
            Zw_raw = (wr_raw.astype(np.float32) - 8192.0) * 0.25 + w_height_off
            w_cell = has_water[:-1, :-1] | has_water[:-1, 1:] | has_water[1:, :-1] | has_water[1:, 1:]
            ys_w, xs_w = np.nonzero(w_cell)
            if len(ys_w) > 0:
                wv_list: List[np.ndarray] = []
                wuv_list: List[np.ndarray] = []
                wc_list: List[np.ndarray] = []
                shore_em: List[Tuple[float, float, float, float, float, float]] = []
                for gy, gx in zip(ys_w.tolist(), xs_w.tolist()):
                    zw00 = float(Zw_raw[gy, gx])
                    zw10 = float(Zw_raw[gy, gx + 1])
                    zw01 = float(Zw_raw[gy + 1, gx])
                    zw11 = float(Zw_raw[gy + 1, gx + 1])
                    z00, z10, z01, z11 = float(Z[gy, gx]), float(Z[gy, gx + 1]), float(Z[gy + 1, gx]), float(Z[gy + 1, gx + 1])
                    if max(zw00, zw10, zw01, zw11) <= min(z00, z10, z01, z11) - 2.0:
                        continue
                    x0, x1 = float(xs[gx]), float(xs[gx + 1])
                    y0, y1 = float(ys[gy]), float(ys[gy + 1])

                    # 提取岸线交点与指向岸边的单位法线，供魔兽原版 ShorelineParticleXY.blp 拍岸浪花使用
                    zw_m = 0.25 * (zw00 + zw10 + zw01 + zw11)
                    d00, d10, d11, d01 = zw_m - z00, zw_m - z10, zw_m - z11, zw_m - z01
                    if (min(d00, d10, d11, d01) < -2.0) and (max(d00, d10, d11, d01) > 2.0):
                        pts: List[Tuple[float, float]] = []
                        edge_defs = (
                            ((x0, y0), (x1, y0), d00, d10),
                            ((x1, y0), (x1, y1), d10, d11),
                            ((x1, y1), (x0, y1), d11, d01),
                            ((x0, y1), (x0, y0), d01, d00),
                        )
                        for (ax, ay), (bx, by), da, db in edge_defs:
                            if (da <= 0.0 < db) or (db <= 0.0 < da):
                                t_e = da / (da - db) if abs(da - db) > 1e-5 else 0.5
                                pts.append((ax + (bx - ax) * t_e, ay + (by - ay) * t_e))
                        if len(pts) >= 2:
                            (p0x, p0y), (p1x, p1y) = pts[0], pts[1]
                            ex, ey = p1x - p0x, p1y - p0y
                            elen = math.hypot(ex, ey)
                            if elen > 16.0:
                                # 指向岸边（干地 d <= 0 一侧）的单位法线
                                nx_s, ny_s = -ey / elen, ex / elen
                                dry_pts = [(cx, cy) for cx, cy, dd in ((x0, y0, d00), (x1, y0, d10), (x1, y1, d11), (x0, y1, d01)) if dd <= 0]
                                d_cx = sum(p[0] for p in dry_pts) / max(1, len(dry_pts))
                                d_cy = sum(p[1] for p in dry_pts) / max(1, len(dry_pts))
                                mid_x, mid_y = 0.5 * (p0x + p1x), 0.5 * (p0y + p1y)
                                if (d_cx - mid_x) * nx_s + (d_cy - mid_y) * ny_s < 0.0:
                                    nx_s, ny_s = -nx_s, -ny_s
                                phase = float(((gx * 37 + gy * 73) % 100)) / 100.0
                                shore_em.append((mid_x, mid_y, zw_m + 1.4, nx_s, ny_s, phase))

                    def _wcol(zw_c: float, zg_c: float) -> Tuple[float, float, float, float]:
                        # 对齐魔兽 Water.slk：岸边柔和蓝白透明过渡，浅水清透显底，深水浓郁不透明钴蓝（避免亮白三角块）
                        d = max(0.0, zw_c - zg_c)
                        if d < 56.0:
                            t = d / 56.0
                            r = 0.62 + (float(smax[0]) * 0.96 - 0.62) * t
                            g = 0.68 + (float(smax[1]) * 1.02 - 0.68) * t
                            b = 0.88 + (float(smax[2]) * 1.00 - 0.88) * t
                            a = 0.05 + (0.60 - 0.05) * t
                            return (min(1.0, r), min(1.0, g), min(1.0, b), a)
                        t = min(1.0, (d - 56.0) / 115.0)
                        r = float(smax[0]) * 0.96 + (float(dmax[0]) * 0.58 - float(smax[0]) * 0.96) * t
                        g = float(smax[1]) * 1.02 + (float(dmax[1]) * 0.68 - float(smax[1]) * 1.02) * t
                        b = float(smax[2]) * 1.00 + (float(dmax[2]) * 0.98 - float(smax[2]) * 1.00) * t
                        a = 0.60 + (0.94 - 0.60) * t
                        return (min(1.0, r), min(1.0, g), min(1.0, b), a)

                    c00 = _wcol(zw00, z00)
                    c10 = _wcol(zw10, z10)
                    c01 = _wcol(zw01, z01)
                    c11 = _wcol(zw11, z11)
                    u0, u1 = gx * w_uv_step, (gx + 1) * w_uv_step
                    v0, v1 = gy * w_uv_step, (gy + 1) * w_uv_step
                    wv_list.append(np.array([[x0, y0, zw00], [x1, y0, zw10], [x1, y1, zw11], [x0, y0, zw00], [x1, y1, zw11], [x0, y1, zw01]], dtype=np.float32))
                    wuv_list.append(np.array([[u0, v0], [u1, v0], [u1, v1], [u0, v0], [u1, v1], [u0, v1]], dtype=np.float32))
                    wc_list.append(np.array([c00, c10, c11, c00, c11, c01], dtype=np.float32))
                if wv_list:
                    self._water_verts = np.ascontiguousarray(np.concatenate(wv_list, axis=0), dtype=np.float32)
                    self._water_uvs = np.ascontiguousarray(np.concatenate(wuv_list, axis=0), dtype=np.float32)
                    self._water_cols = np.ascontiguousarray(np.concatenate(wc_list, axis=0), dtype=np.float32)
                    self._shore_emitters = shore_em
                else:
                    self._water_verts = self._water_uvs = self._water_cols = None
                    self._shore_emitters = []
            else:
                self._water_verts = self._water_uvs = self._water_cols = None
                self._shore_emitters = []
        else:
            self._water_verts = self._water_uvs = self._water_cols = None
            self._shore_emitters = []
            self._shore_verts = self._shore_uvs = self._shore_cols = None
        self._sync_anim_timer()

        self._mesh_dirty = False

    def _read_w3i_camera_bounds(self, w3e: W3eMap) -> Tuple[float, float, float, float]:
        """读取地图镜头范围（优先二进制 map/war3map.w3i，回退旧版 table/w3i.ini），带缓存避免拖拽每帧读盘。"""
        cached = getattr(self, "_w3i_bounds_cache", None)
        if cached is not None:
            return cached
        min_x = w3e.center_x + 4.0 * 128.0
        min_y = w3e.center_y + 4.0 * 128.0
        max_x = w3e.center_x + (w3e.grid_w - 5.0) * 128.0
        max_y = w3e.center_y + (w3e.grid_h - 5.0) * 128.0
        if self._asset_loader is not None and self._asset_loader._map_lni_dir is not None:
            base_dir = self._asset_loader._map_lni_dir
            w3i_bin = base_dir / "map" / "war3map.w3i"
            if w3i_bin.is_file():
                try:
                    from ..w3i_binary import load_w3i

                    cb = load_w3i(w3i_bin).camera_bounds
                    if len(cb) >= 4:
                        xs_b = cb[0::2]
                        ys_b = cb[1::2]
                        res = (float(min(xs_b)), float(min(ys_b)), float(max(xs_b)), float(max(ys_b)))
                        self._w3i_bounds_cache = res
                        return res
                except Exception:
                    pass
            w3i = base_dir / "table" / "w3i.ini"
            if w3i.is_file():
                try:
                    import re
                    txt = w3i.read_text(encoding="utf-8", errors="ignore")
                    m = re.search(r"镜头范围\s*=\s*\{([^}]+)\}", txt)
                    if m:
                        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", m.group(1))]
                        if len(nums) >= 4:
                            xs_b = nums[0::2]
                            ys_b = nums[1::2]
                            min_x, max_x = min(xs_b), max(xs_b)
                            min_y, max_y = min(ys_b), max(ys_b)
                except Exception:
                    pass
        res = (min_x, min_y, max_x, max_y)
        self._w3i_bounds_cache = res
        return res

    def _compute_boundary_fade(self, XX: np.ndarray, YY: np.ndarray, hard_mask: np.ndarray, w3e: W3eMap) -> np.ndarray:
        """计算魔兽3 地图边界与黑幕的柔和渐变阴影因子（0.14 边界黑幕 -> 约 2 格平滑过渡到 1.0 可玩区）。"""
        min_x, min_y, max_x, max_y = self._read_w3i_camera_bounds(w3e)
        # 距可玩区边界的有符号距离（>0 在可玩区内，<0 在边界黑幕外）
        d_in = np.minimum(np.minimum(XX - min_x, max_x - XX), np.minimum(YY - min_y, max_y - YY))
        # 在 [-160, +160] 世界单位（约 2.5 格）内做平滑 S 曲线渐隐，与 WE 边界黑幕过渡完全一致
        t = np.clip((d_in + 160.0) / 320.0, 0.0, 1.0)
        smooth_edge = t * t * (3.0 - 2.0 * t)
        fade = 0.14 + 0.86 * smooth_edge

        if np.any(hard_mask):
            # 对齐魔兽3 游戏内黑幕：凡带 0x80 边界黑幕或 0x4000 边缘位的顶点直接压至纯黑 (0.03)，
            # 由 GPU 顶点线性插值自然形成紧贴网格的 1 格黑边过渡，不再做模糊冲淡
            fade = np.where(hard_mask, 0.03, fade)
        return fade.astype(np.float32)

    def _load_war3_shd_rgba(self, w3e: W3eMap) -> Optional[Tuple[int, int, bytes]]:
        """严格读取魔兽原版 war3map.shd（每格 4x4 预计算阴影图）；若不存在或全 0 则返回 None（对齐 WE）。"""
        if self._asset_loader is None or self._asset_loader._map_lni_dir is None:
            return None
        shd_path = self._asset_loader._map_lni_dir / "map" / "war3map.shd"
        if not shd_path.is_file():
            return None
        sw, sh = (w3e.grid_w - 1) * 4, (w3e.grid_h - 1) * 4
        if sw <= 0 or sh <= 0:
            return None
        try:
            raw = shd_path.read_bytes()
            if len(raw) < sw * sh:
                return None
            shd = (np.frombuffer(raw[: sw * sh], dtype=np.uint8).reshape(sh, sw) > 127).astype(np.float32)
            if not np.any(shd > 0.0):
                return None
            sp = np.pad(shd, 1, mode="edge")
            shd = (
                sp[:-2, :-2] + 2.0 * sp[:-2, 1:-1] + sp[:-2, 2:]
                + 2.0 * sp[1:-1, :-2] + 4.0 * sp[1:-1, 1:-1] + 2.0 * sp[1:-1, 2:]
                + sp[2:, :-2] + 2.0 * sp[2:, 1:-1] + sp[2:, 2:]
            ) / 16.0
            rgba = np.zeros((sh, sw, 4), dtype=np.uint8)
            rgba[:, :, 3] = np.clip(shd * 105.0, 0, 128).astype(np.uint8)
            return (sw, sh, rgba.tobytes())
        except Exception:
            return None

    def sample_ground_z(self, gx: float, gy: float) -> float:
        if self._Z_grid is None:
            return 0.0
        x = max(0.0, min(self._gw - 1.001, float(gx)))
        y = max(0.0, min(self._gh - 1.001, float(gy)))
        x0, y0 = int(x), int(y)
        fx, fy = x - x0, y - y0
        z = self._Z_grid
        return (
            (float(z[y0, x0]) * (1 - fx) + float(z[y0, x0 + 1]) * fx) * (1 - fy)
            + (float(z[y0 + 1, x0]) * (1 - fx) + float(z[y0 + 1, x0 + 1]) * fx) * fy
        )

    def project_world(self, wx: float, wy: float, wz: float) -> Optional[Tuple[float, float, float]]:
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        rel = np.array([wx - float(eye[0]), wy - float(eye[1]), wz - float(eye[2])], dtype=np.float32)
        cz = float(np.dot(rel, forward))
        if cz <= 25.0:
            return None
        cx = float(np.dot(rel, right))
        cy = float(np.dot(rel, up))
        f = (vh * 0.5) / math.tan(math.radians(self.cam.fov_y_deg) * 0.5)
        sx = vw * 0.5 + (cx / cz) * f
        sy = vh * 0.5 - (cy / cz) * f
        return (sx, sy, cz)

    def _project_world_batch(self, pts: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """用 NumPy 批量将 (M, 3) 世界坐标投影为屏幕坐标 (sx, sy, cz)。"""
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        rel = pts - np.asarray(eye, dtype=np.float32)
        cz = rel @ np.asarray(forward, dtype=np.float32)
        cx = rel @ np.asarray(right, dtype=np.float32)
        cy = rel @ np.asarray(up, dtype=np.float32)
        f = np.float32((vh * 0.5) / math.tan(math.radians(self.cam.fov_y_deg) * 0.5))
        safe_cz = np.where(cz > 1.0, cz, np.float32(1.0))
        sx = np.float32(vw * 0.5) + (cx / safe_cz) * f
        sy = np.float32(vh * 0.5) - (cy / safe_cz) * f
        return sx, sy, cz

    def screen_to_grid(self, sx: float, sy: float) -> Tuple[float, float]:
        assert self._w3e is not None
        vw = max(1, self.width())
        vh = max(1, self.height())
        eye, forward, right, up = self.cam.basis()
        f = (vh * 0.5) / math.tan(math.radians(self.cam.fov_y_deg) * 0.5)
        ndc_x = (sx - vw * 0.5) / f
        ndc_y = (vh * 0.5 - sy) / f
        ray = forward + right * float(ndc_x) + up * float(ndc_y)
        ray /= float(np.linalg.norm(ray) + 1e-8)

        t_max = max(9000.0, self.cam.distance * 4.5)
        step = max(32.0, self.cam.distance * 0.018)
        prev_t = 30.0
        hit_lo = hit_hi = -1.0
        t = prev_t
        while t <= t_max:
            px = float(eye[0] + ray[0] * t)
            py = float(eye[1] + ray[1] * t)
            pz = float(eye[2] + ray[2] * t)
            gx, gy = self._w3e.world_to_grid(px, py)
            if 0.0 <= gx <= self._w3e.grid_w - 1 and 0.0 <= gy <= self._w3e.grid_h - 1:
                if pz <= self.sample_ground_z(gx, gy):
                    hit_lo, hit_hi = prev_t, t
                    break
            prev_t = t
            t += step

        if hit_hi > 0.0:
            lo, hi = hit_lo, hit_hi
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                px = float(eye[0] + ray[0] * mid)
                py = float(eye[1] + ray[1] * mid)
                pz = float(eye[2] + ray[2] * mid)
                gx, gy = self._w3e.world_to_grid(px, py)
                if pz <= self.sample_ground_z(gx, gy):
                    hi = mid
                else:
                    lo = mid
            gx, gy = self._w3e.world_to_grid(float(eye[0] + ray[0] * hi), float(eye[1] + ray[1] * hi))
        elif abs(float(ray[2])) > 1e-5:
            tp = (self.cam.target_z - float(eye[2])) / float(ray[2])
            if tp > 0:
                gx, gy = self._w3e.world_to_grid(float(eye[0] + ray[0] * tp), float(eye[1] + ray[1] * tp))
            else:
                gx, gy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
        else:
            gx, gy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)

        if self._snap_units > 0:
            step_g = self._snap_units / 128.0
            gx = round(gx / step_g) * step_g
            gy = round(gy / step_g) * step_g
        return (gx, gy)

    # ── OpenGL 生命周期与 GPU 渲染 ───────────────────────────────────────────
    def initializeGL(self) -> None:
        self._vbo_supported = bool(
            getattr(GL, "glGenBuffers", None)
            and getattr(GL, "glBindBuffer", None)
            and getattr(GL, "glBufferData", None)
            and getattr(GL, "glBufferSubData", None)
            and getattr(GL, "glDeleteBuffers", None)
        )
        GL.glClearColor(0.05, 0.07, 0.10, 1.0)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glShadeModel(GL.GL_SMOOTH)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)

        # 定向太阳光（对齐 WE 温暖明快光照）
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.12, 0.19, 0.28, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.43, 0.62, 0.84, 1.0))

    def resizeGL(self, w: int, h: int) -> None:
        dpr = self.devicePixelRatioF()
        GL.glViewport(0, 0, max(1, int(w * dpr)), max(1, int(h * dpr)))

    def _clamp_camera_above_terrain(self) -> None:
        """防止镜头穿地或穿入高山/悬崖内部（对齐 WE 镜头防穿透机制）。"""
        if self._w3e is None or self._Z_grid is None:
            return
        tgx, tgy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
        if 0.0 <= tgx <= self._w3e.grid_w - 1 and 0.0 <= tgy <= self._w3e.grid_h - 1:
            self.cam.target_z = self.sample_ground_z(tgx, tgy)
        eye, _f, _r, _u = self.cam.basis()
        egx, egy = self._w3e.world_to_grid(float(eye[0]), float(eye[1]))
        if 0.0 <= egx <= self._w3e.grid_w - 1 and 0.0 <= egy <= self._w3e.grid_h - 1:
            g_eye = self.sample_ground_z(egx, egy)
            min_eye_z = g_eye + 160.0
            if float(eye[2]) < min_eye_z:
                self.cam.target_z += (min_eye_z - float(eye[2]))

    def _apply_camera_matrices(self) -> None:
        self._clamp_camera_above_terrain()
        vw = max(1, self.width())
        vh = max(1, self.height())
        aspect = vw / float(vh)
        fov_rad = math.radians(self.cam.fov_y_deg)
        f = 1.0 / math.tan(fov_rad * 0.5)
        z_near, z_far = 16.0, 28000.0
        proj = np.array(
            [
                [f / aspect, 0.0, 0.0, 0.0],
                [0.0, f, 0.0, 0.0],
                [0.0, 0.0, (z_far + z_near) / (z_near - z_far), -1.0],
                [0.0, 0.0, (2.0 * z_far * z_near) / (z_near - z_far), 0.0],
            ],
            dtype=np.float32,
        )
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadMatrixf(proj)

        eye, forward, right, up = self.cam.basis()
        # 列主序 View 矩阵
        mv = np.array(
            [
                [right[0], up[0], -forward[0], 0.0],
                [right[1], up[1], -forward[1], 0.0],
                [right[2], up[2], -forward[2], 0.0],
                [
                    -float(np.dot(right, eye)),
                    -float(np.dot(up, eye)),
                    float(np.dot(forward, eye)),
                    1.0,
                ],
            ],
            dtype=np.float32,
        )
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadMatrixf(mv)
        _cc, _amb, _diff, sun_dir, _fc, _f0, _f1 = self._current_lighting_params()
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, sun_dir)

    def _get_unit_gl_tex(self, tex_path: str, team_rgb_hex: str = "") -> int:
        key = f"{tex_path.strip().lower()}|{team_rgb_hex}"
        if key in self._unit_gl_tex_cache:
            return self._unit_gl_tex_cache[key]
        if self._asset_loader is None or not tex_path:
            self._unit_gl_tex_cache[key] = 0
            return 0
        img = self._asset_loader.load_blp(tex_path)
        if img is None:
            self._unit_gl_tex_cache[key] = 0
            return 0
        rgba = img.convert("RGBA")
        if team_rgb_hex:
            # 魔兽双层材质（底层 TeamColor + 顶层主贴图）：Alpha 透明区域透出玩家队伍色
            arr = np.array(rgba, dtype=np.float32)
            a = arr[:, :, 3:4] / 255.0
            tr, tg, tb = _hex_to_rgb_f(team_rgb_hex)
            team = np.array([tr * 255.0, tg * 255.0, tb * 255.0], dtype=np.float32).reshape(1, 1, 3)
            comp = np.clip(arr[:, :, :3] * a + team * (1.0 - a), 0, 255).astype(np.uint8)
            out = np.empty((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
            out[:, :, :3] = comp
            out[:, :, 3] = 255
            rgba = Image.fromarray(out, "RGBA")
        tw, th = rgba.size
        tid = int(GL.glGenTextures(1))
        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_REPEAT)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_REPEAT)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, tw, th, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, rgba.tobytes())
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        self._unit_gl_tex_cache[key] = tid
        return tid

    def _get_unit_textured_model(self, model_path: str) -> Optional[MdxTexturedModel]:
        key = model_path.strip().lower()
        if key in self._mdx_tex_cache:
            return self._mdx_tex_cache[key]
        if self._asset_loader is None or not model_path:
            self._mdx_tex_cache[key] = None
            return None
        mdl = self._asset_loader.load_mdx_textured(model_path)
        self._mdx_tex_cache[key] = mdl
        return mdl

    def _build_grid_full_verts(self, *, step4_only: bool) -> np.ndarray:
        """用 NumPy 向量化构建全图 512 大网格或 128 标准网格顶点数组 (N, 3) float32。"""
        w3e = self._w3e
        Z = self._Z_grid
        if w3e is None or Z is None or self._gw < 2 or self._gh < 2:
            return np.empty((0, 3), dtype=np.float32)
        gw, gh = self._gw, self._gh
        xs = w3e.center_x + np.arange(gw, dtype=np.float32) * 128.0
        ys = w3e.center_y + np.arange(gh, dtype=np.float32) * 128.0
        z_lift = np.float32(3.2 if step4_only else 2.6)
        if step4_only:
            row_idx = np.arange(0, gh, 4, dtype=np.int32)
            col_idx = np.arange(0, gw, 4, dtype=np.int32)
        else:
            all_r = np.arange(gh, dtype=np.int32)
            all_c = np.arange(gw, dtype=np.int32)
            row_idx = all_r[(all_r % 4) != 0]
            col_idx = all_c[(all_c % 4) != 0]
        parts: List[np.ndarray] = []
        if len(row_idx) > 0:
            hv = np.empty((len(row_idx), gw - 1, 2, 3), dtype=np.float32)
            hv[:, :, 0, 0] = xs[:-1][None, :]
            hv[:, :, 1, 0] = xs[1:][None, :]
            hv[:, :, 0, 1] = ys[row_idx][:, None]
            hv[:, :, 1, 1] = ys[row_idx][:, None]
            hv[:, :, 0, 2] = Z[row_idx, :-1] + z_lift
            hv[:, :, 1, 2] = Z[row_idx, 1:] + z_lift
            parts.append(hv.reshape(-1, 3))
        if len(col_idx) > 0:
            vv = np.empty((gh - 1, len(col_idx), 2, 3), dtype=np.float32)
            vv[:, :, 0, 0] = xs[col_idx][None, :]
            vv[:, :, 1, 0] = xs[col_idx][None, :]
            vv[:, :, 0, 1] = ys[:-1][:, None]
            vv[:, :, 1, 1] = ys[1:][:, None]
            vv[:, :, 0, 2] = Z[:-1, col_idx] + z_lift
            vv[:, :, 1, 2] = Z[1:, col_idx] + z_lift
            parts.append(vv.reshape(-1, 3))
        if not parts:
            return np.empty((0, 3), dtype=np.float32)
        return np.ascontiguousarray(np.concatenate(parts, axis=0), dtype=np.float32)

    def _build_grid_sub_verts(
        self,
        cgx: int,
        cgy: int,
        radius: int,
        fracs: Tuple[float, ...],
        z_lift: float,
    ) -> np.ndarray:
        """用 NumPy 向量化构建视口中心局部 64 建筑半格或 32 寻路微格顶点数组 (N, 3) float32。"""
        w3e = self._w3e
        Z = self._Z_grid
        if w3e is None or Z is None or self._gw < 2 or self._gh < 2:
            return np.empty((0, 3), dtype=np.float32)
        x0 = max(0, int(cgx) - radius)
        x1 = min(self._gw - 2, int(cgx) + radius)
        y0 = max(0, int(cgy) - radius)
        y1 = min(self._gh - 2, int(cgy) + radius)
        if x1 < x0 or y1 < y0:
            return np.empty((0, 3), dtype=np.float32)
        wx0 = w3e.center_x + np.arange(x0, x1 + 1, dtype=np.float32) * 128.0
        wy0 = w3e.center_y + np.arange(y0, y1 + 1, dtype=np.float32) * 128.0
        Z00 = Z[y0 : y1 + 1, x0 : x1 + 1]
        Z01 = Z[y0 : y1 + 1, x0 + 1 : x1 + 2]
        Z10 = Z[y0 + 1 : y1 + 2, x0 : x1 + 1]
        Z11 = Z[y0 + 1 : y1 + 2, x0 + 1 : x1 + 2]
        ny, nx = Z00.shape
        zl = np.float32(z_lift)
        parts: List[np.ndarray] = []
        for q in fracs:
            qf = np.float32(q)
            iq = np.float32(1.0 - q)
            # 水平细分线
            hv = np.empty((ny, nx, 2, 3), dtype=np.float32)
            hv[:, :, 0, 0] = wx0[None, :]
            hv[:, :, 1, 0] = (wx0 + 128.0)[None, :]
            wy_q = wy0 + qf * np.float32(128.0)
            hv[:, :, 0, 1] = wy_q[:, None]
            hv[:, :, 1, 1] = wy_q[:, None]
            hv[:, :, 0, 2] = iq * Z00 + qf * Z10 + zl
            hv[:, :, 1, 2] = iq * Z01 + qf * Z11 + zl
            parts.append(hv.reshape(-1, 3))
            # 垂直细分线
            vv = np.empty((ny, nx, 2, 3), dtype=np.float32)
            wx_q = wx0 + qf * np.float32(128.0)
            vv[:, :, 0, 0] = wx_q[None, :]
            vv[:, :, 1, 0] = wx_q[None, :]
            vv[:, :, 0, 1] = wy0[:, None]
            vv[:, :, 1, 1] = (wy0 + 128.0)[:, None]
            vv[:, :, 0, 2] = iq * Z00 + qf * Z01 + zl
            vv[:, :, 1, 2] = iq * Z10 + qf * Z11 + zl
            parts.append(vv.reshape(-1, 3))
        return np.ascontiguousarray(np.concatenate(parts, axis=0), dtype=np.float32)

    def paintGL(self) -> None:
        _t_paint0 = time.perf_counter()
        self._flush_stale_vbos()
        # QPainter 每帧绘制 HUD 会重置 OpenGL 状态（关闭 GL_DEPTH_TEST），必须在每帧开头重新启用 3D 深度、光照与雾效状态
        GL.glPushAttrib(GL.GL_ALL_ATTRIB_BITS)
        clear_c, amb_c, diff_c, _sun_dir, fog_c, fog_s, fog_e = self._current_lighting_params()
        GL.glClearColor(*clear_c)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glShadeModel(GL.GL_SMOOTH)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.0, 0.0, 0.0, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb_c)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff_c)
        # 魔兽3 远景线性大气雾（自动联动昼夜时段与迷雾天气 FDwh/FDbl/RAhr/SNhs）
        GL.glEnable(GL.GL_FOG)
        GL.glFogi(GL.GL_FOG_MODE, GL.GL_LINEAR)
        GL.glFogfv(GL.GL_FOG_COLOR, fog_c)
        GL.glFogf(GL.GL_FOG_START, fog_s)
        GL.glFogf(GL.GL_FOG_END, fog_e)

        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        if self._w3e is None:
            GL.glPopAttrib()
            return
        self._ensure_terrain_mesh()
        self._apply_camera_matrices()

        # 1. GPU 分批次绘制原版 BLP 贴图 3D 地形基底层与悬崖石壁 + 16 格四角透明过渡叠加层
        if self._terr_batches or self._terr_overlay_batches:
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            # 1a. 不透明基底层 + 3D 悬崖模型（GPU VBO 驻留显存，告别每帧 CPU->GPU 拷贝）
            GL.glDisable(GL.GL_BLEND)
            GL.glDepthMask(GL.GL_TRUE)
            for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_batches.items():
                _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                if tkey.startswith("__cliff__"):
                    fb_rgb = (115, 108, 98)
                elif tkey == "__blight__":
                    fb_rgb = (82, 66, 94)
                tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                if self._vbo_supported:
                    vbo_rec = self._terr_batch_vbos.get(tkey)
                    if vbo_rec is None:
                        vid, offs = self._upload_vbo_arrays(v_arr, n_arr, uv_arr, c_arr)
                        vbo_rec = (vid, len(v_arr), offs[1], offs[2], offs[3])
                        self._terr_batch_vbos[tkey] = vbo_rec
                    vid, n_verts, n_off, uv_off, c_off = vbo_rec
                    if vid > 0:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(n_off))
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(uv_off))
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(c_off))
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, n_verts)
                        continue
                if self._vbo_supported:
                    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv_arr)
                GL.glColorPointer(3, GL.GL_FLOAT, 0, c_arr)
                GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
            # 1b. 16 格四角透明过渡叠加层（按 tileset 优先级升序，带多边形偏移杜绝 Z-Fighting）
            if self._terr_overlay_batches:
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDepthMask(GL.GL_FALSE)
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glPolygonOffset(-1.0, -1.0)
                if self._vbo_supported and len(self._terr_overlay_vbos) != len(self._terr_overlay_batches):
                    for _tk, old_vid, *_ in self._terr_overlay_vbos:
                        self._queue_vbo_delete(old_vid)
                    self._terr_overlay_vbos = []
                    for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_overlay_batches:
                        vid, offs = self._upload_vbo_arrays(v_arr, n_arr, uv_arr, c_arr)
                        self._terr_overlay_vbos.append((tkey, vid, len(v_arr), offs[1], offs[2], offs[3]))
                if self._vbo_supported and len(self._terr_overlay_vbos) == len(self._terr_overlay_batches):
                    for tkey, vid, n_verts, n_off, uv_off, c_off in self._terr_overlay_vbos:
                        if vid <= 0:
                            continue
                        _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                        if tkey == "__blight__":
                            fb_rgb = (82, 66, 94)
                        tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(n_off))
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(uv_off))
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(c_off))
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, n_verts)
                else:
                    if self._vbo_supported:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                    for tkey, (v_arr, n_arr, uv_arr, c_arr) in self._terr_overlay_batches:
                        _lbl, fb_rgb = tile_label_and_rgb(tkey, 0)
                        if tkey == "__blight__":
                            fb_rgb = (82, 66, 94)
                        tid = self._get_terrain_gl_tex(tkey, fb_rgb)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                        GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uv_arr)
                        GL.glColorPointer(3, GL.GL_FLOAT, 0, c_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glDepthMask(GL.GL_TRUE)
            else:
                GL.glEnable(GL.GL_BLEND)
            # 1c. 魔兽原版 4x4/格 高精度软阴影贴图叠加（仅叠在地表，双线性平滑过渡，绝不压黑悬崖石壁）
            if self._shadow_overlay_batch is not None:
                if self._shadow_img_rgba is not None:
                    sw, sh, sbytes = self._shadow_img_rgba
                    if not self._shadow_gl_tex:
                        self._shadow_gl_tex = int(GL.glGenTextures(1))
                    GL.glBindTexture(GL.GL_TEXTURE_2D, self._shadow_gl_tex)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_T, GL.GL_CLAMP_TO_EDGE)
                    GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, sw, sh, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE, sbytes)
                    self._shadow_img_rgba = None
                if self._shadow_gl_tex:
                    sv_arr, suv_arr = self._shadow_overlay_batch
                    GL.glDisable(GL.GL_LIGHTING)
                    GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                    GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glDepthMask(GL.GL_FALSE)
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-2.0, -2.0)
                    GL.glColor4f(1.0, 1.0, 1.0, 1.0)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, self._shadow_gl_tex)
                    if self._vbo_supported:
                        if self._shadow_overlay_vbo is None:
                            svid, soffs = self._upload_vbo_arrays(sv_arr, suv_arr)
                            self._shadow_overlay_vbo = (svid, len(sv_arr), soffs[1])
                        svid, sn_verts, suv_off = self._shadow_overlay_vbo
                        if svid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, svid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(suv_off))
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, sn_verts)
                        else:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv_arr)
                            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv_arr)
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv_arr))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv_arr)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv_arr))
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glDepthMask(GL.GL_TRUE)
                    GL.glEnable(GL.GL_LIGHTING)
            if self._vbo_supported:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisable(GL.GL_TEXTURE_2D)

        # 2. 多级细化 WE 地形网格（NumPy 缓存 + glDrawArrays 批渲染，512/128/64/32 全开依然 60+ FPS）
        if self._grid_level > 0 and self._Z_grid is not None:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            w3e = self._w3e
            cgx, cgy = w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
            icgx, icgy = int(cgx), int(cgy)

            # 2a. 512 大网格（每 4 格，暖金色主线）
            if self._grid_512_verts is None:
                self._grid_512_verts = self._build_grid_full_verts(step4_only=True)
                if self._grid_512_vbo is not None:
                    self._queue_vbo_delete(self._grid_512_vbo[0])
                    self._grid_512_vbo = None
            if len(self._grid_512_verts) > 0:
                GL.glLineWidth(1.8)
                GL.glColor4f(0.95, 0.85, 0.28, 0.68)
                if self._vbo_supported:
                    if self._grid_512_vbo is None:
                        gvid, _ = self._upload_vbo_arrays(self._grid_512_verts)
                        self._grid_512_vbo = (gvid, len(self._grid_512_verts))
                    gvid, gn = self._grid_512_vbo
                    if gvid > 0:
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, gvid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                        GL.glDrawArrays(GL.GL_LINES, 0, gn)
                        GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_512_verts)
                        GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_512_verts))
                else:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_512_verts)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_512_verts))

            # 2b. 128 标准地形格（每 1 格）
            if self._grid_level <= 128:
                if self._grid_128_verts is None:
                    self._grid_128_verts = self._build_grid_full_verts(step4_only=False)
                    if self._grid_128_vbo is not None:
                        self._queue_vbo_delete(self._grid_128_vbo[0])
                        self._grid_128_vbo = None
                if len(self._grid_128_verts) > 0:
                    GL.glLineWidth(1.05)
                    GL.glColor4f(0.84, 0.94, 0.90, 0.38)
                    if self._vbo_supported:
                        if self._grid_128_vbo is None:
                            gvid, _ = self._upload_vbo_arrays(self._grid_128_verts)
                            self._grid_128_vbo = (gvid, len(self._grid_128_verts))
                        gvid, gn = self._grid_128_vbo
                        if gvid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, gvid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glDrawArrays(GL.GL_LINES, 0, gn)
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_128_verts)
                            GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_128_verts))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._grid_128_verts)
                        GL.glDrawArrays(GL.GL_LINES, 0, len(self._grid_128_verts))

            # 2c. 64 建筑半格（视口中心 ±16 格内绘制，相机跨格时按需 NumPy 重建）
            if self._grid_level <= 64:
                if self._grid_64_cache is None or self._grid_64_cache[0] != icgx or self._grid_64_cache[1] != icgy:
                    self._grid_64_cache = (icgx, icgy, self._build_grid_sub_verts(icgx, icgy, 16, (0.5,), 2.2))
                g64 = self._grid_64_cache[2]
                if len(g64) > 0:
                    GL.glLineWidth(0.85)
                    GL.glColor4f(0.38, 0.84, 0.98, 0.34)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, g64)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(g64))

            # 2d. 32 寻路微格（视口中心 ±9 格内绘制 1/4 格细分线，相机跨格时按需 NumPy 重建）
            if self._grid_level <= 32:
                if self._grid_32_cache is None or self._grid_32_cache[0] != icgx or self._grid_32_cache[1] != icgy:
                    self._grid_32_cache = (icgx, icgy, self._build_grid_sub_verts(icgx, icgy, 9, (0.25, 0.75), 2.0))
                g32 = self._grid_32_cache[2]
                if len(g32) > 0:
                    GL.glLineWidth(0.75)
                    GL.glColor4f(0.96, 0.62, 0.90, 0.30)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, g32)
                    GL.glDrawArrays(GL.GL_LINES, 0, len(g32))

            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 2e. 32 精度 WPM 4×4 寻路微格全图叠加（NumPy 向量化缓存 + glDrawArrays 零截断 + PolygonOffset 防山坡穿模）
        if self._pathing_mode != "off" and self._Z_grid is not None:
            w3e = self._w3e
            Z = self._Z_grid
            if self._wpm_grid_cache is None or len(self._wpm_grid_cache) != w3e.wpm_w * w3e.wpm_h:
                self._wpm_grid_cache = w3e.build_wpm_grid(apply_override=True)
                self._wpm_vbo_cache = None
            wpm = self._wpm_grid_cache
            pw, ph = w3e.wpm_w, w3e.wpm_h
            ov = w3e.wpm_override
            show_all_cells = (self._pathing_mode == "wpm_fine")
            has_any_ov = (ov is not None)
            if show_all_cells or has_any_ov:
                if self._wpm_vbo_cache is None or self._wpm_vbo_cache[0] != self._pathing_mode:
                    wpm_arr = np.frombuffer(wpm, dtype=np.uint8).reshape(ph, pw)
                    if ov is not None and len(ov) == pw * ph:
                        is_custom_arr = np.frombuffer(ov, dtype=np.uint8).reshape(ph, pw) != 0xFF
                    else:
                        is_custom_arr = np.zeros((ph, pw), dtype=bool)

                    mask = np.ones((ph, pw), dtype=bool) if show_all_cells else is_custom_arr.copy()
                    mask &= (wpm_arr != 0) | is_custom_arr
                    if self._pathing_mode == "walk_only":
                        mask &= ((wpm_arr & 0x02) != 0) | ((wpm_arr == 0) & is_custom_arr)
                    elif self._pathing_mode == "fly_only":
                        mask &= ((wpm_arr & 0x04) != 0) | ((wpm_arr == 0) & is_custom_arr)

                    py_i, px_i = np.nonzero(mask)
                    n_cells = len(px_i)
                    if n_cells > 0:
                        fl = wpm_arr[py_i, px_i]
                        ic = is_custom_arr[py_i, px_i]
                        cols = np.empty((n_cells, 4), dtype=np.float32)
                        cols[:] = (0.75, 0.40, 0.96, 0.45)
                        cols[(fl == 0) & ic] = (0.22, 0.94, 0.48, 0.50)
                        cols[(fl & 0x08) != 0] = (0.98, 0.82, 0.14, 0.52)
                        cols[(fl & 0x04) != 0] = (0.20, 0.66, 1.00, 0.56)
                        cols[((fl & 0x02) != 0) & ((fl & 0x08) == 0)] = (0.98, 0.56, 0.20, 0.56)
                        cols[(fl & 0x0A) == 0x0A] = (0.96, 0.22, 0.22, 0.56)
                        cols[(fl & 0x0E) == 0x0E] = (0.92, 0.14, 0.56, 0.62)

                        gx = np.minimum(px_i >> 2, self._gw - 2)
                        gy = np.minimum(py_i >> 2, self._gh - 2)
                        fx0 = (px_i & 3).astype(np.float32) * 0.25
                        fx1 = fx0 + 0.25
                        fy0 = (py_i & 3).astype(np.float32) * 0.25
                        fy1 = fy0 + 0.25

                        wx0 = w3e.center_x + (gx.astype(np.float32) + fx0) * 128.0
                        wx1 = wx0 + 32.0
                        wy0 = w3e.center_y + (gy.astype(np.float32) + fy0) * 128.0
                        wy1 = wy0 + 32.0

                        z00 = Z[gy, gx].astype(np.float32)
                        z10 = Z[gy, gx + 1].astype(np.float32)
                        z01 = Z[gy + 1, gx].astype(np.float32)
                        z11 = Z[gy + 1, gx + 1].astype(np.float32)
                        zb0 = z00 + (z10 - z00) * fx0
                        zb1 = z00 + (z10 - z00) * fx1
                        zt0 = z01 + (z11 - z01) * fx0
                        zt1 = z01 + (z11 - z01) * fx1

                        lift = 6.5
                        z_bl = zb0 + (zt0 - zb0) * fy0 + lift
                        z_br = zb1 + (zt1 - zb1) * fy0 + lift
                        z_tr = zb1 + (zt1 - zb1) * fy1 + lift
                        z_tl = zb0 + (zt0 - zb0) * fy1 + lift

                        verts = np.empty((n_cells, 4, 3), dtype=np.float32)
                        verts[:, 0, 0], verts[:, 0, 1], verts[:, 0, 2] = wx0, wy0, z_bl
                        verts[:, 1, 0], verts[:, 1, 1], verts[:, 1, 2] = wx1, wy0, z_br
                        verts[:, 2, 0], verts[:, 2, 1], verts[:, 2, 2] = wx1, wy1, z_tr
                        verts[:, 3, 0], verts[:, 3, 1], verts[:, 3, 2] = wx0, wy1, z_tl
                        verts_flat = np.ascontiguousarray(verts.reshape(-1, 3))
                        cols_flat = np.ascontiguousarray(np.repeat(cols, 4, axis=0))
                    else:
                        verts_flat = np.empty((0, 3), dtype=np.float32)
                        cols_flat = np.empty((0, 4), dtype=np.float32)
                    self._wpm_vbo_cache = (self._pathing_mode, verts_flat, cols_flat)
                    if self._wpm_quad_vbo is not None:
                        self._queue_vbo_delete(self._wpm_quad_vbo[0])
                        self._wpm_quad_vbo = None

                _, verts_flat, cols_flat = self._wpm_vbo_cache
                if len(verts_flat) > 0:
                    GL.glDisable(GL.GL_LIGHTING)
                    GL.glDisable(GL.GL_TEXTURE_2D)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-2.0, -6.0)
                    GL.glDepthMask(GL.GL_FALSE)
                    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glEnableClientState(GL.GL_COLOR_ARRAY)
                    if self._vbo_supported:
                        if self._wpm_quad_vbo is None:
                            wvid, woffs = self._upload_vbo_arrays(verts_flat, cols_flat)
                            self._wpm_quad_vbo = (wvid, len(verts_flat), woffs[1])
                        wvid, wn, wc_off = self._wpm_quad_vbo
                        if wvid > 0:
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, wvid)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glColorPointer(4, GL.GL_FLOAT, 0, ctypes.c_void_p(wc_off))
                            GL.glDrawArrays(GL.GL_QUADS, 0, wn)
                            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts_flat)
                            GL.glColorPointer(4, GL.GL_FLOAT, 0, cols_flat)
                            GL.glDrawArrays(GL.GL_QUADS, 0, len(verts_flat))
                    else:
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, verts_flat)
                        GL.glColorPointer(4, GL.GL_FLOAT, 0, cols_flat)
                        GL.glDrawArrays(GL.GL_QUADS, 0, len(verts_flat))
                    GL.glDisableClientState(GL.GL_COLOR_ARRAY)
                    GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glDepthMask(GL.GL_TRUE)
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)

                if show_all_cells:
                    if self._wpm_lines_cache is None:
                        tw, th = self._gw - 1, self._gh - 1
                        if tw > 0 and th > 0:
                            gy_a, gx_a = np.mgrid[0:th, 0:tw]
                            wx0 = (w3e.center_x + gx_a.astype(np.float32) * 128.0).ravel()
                            wy0 = (w3e.center_y + gy_a.astype(np.float32) * 128.0).ravel()
                            z00 = Z[:th, :tw].astype(np.float32).ravel()
                            z10 = Z[:th, 1 : tw + 1].astype(np.float32).ravel()
                            z01 = Z[1 : th + 1, :tw].astype(np.float32).ravel()
                            z11 = Z[1 : th + 1, 1 : tw + 1].astype(np.float32).ravel()
                            n_tiles = len(wx0)
                            # 每格 4 条横线 + 4 条竖线，共 8 条线段（16 个顶点），全图静态锚定不随镜头移动
                            segs = np.empty((n_tiles, 8, 2, 3), dtype=np.float32)
                            lift_l = 7.0
                            for k in range(4):
                                t = k * 0.25
                                segs[:, k, 0, 0] = wx0
                                segs[:, k, 0, 1] = wy0 + t * 128.0
                                segs[:, k, 0, 2] = z00 + (z01 - z00) * t + lift_l
                                segs[:, k, 1, 0] = wx0 + 128.0
                                segs[:, k, 1, 1] = wy0 + t * 128.0
                                segs[:, k, 1, 2] = z10 + (z11 - z10) * t + lift_l

                                segs[:, 4 + k, 0, 0] = wx0 + t * 128.0
                                segs[:, 4 + k, 0, 1] = wy0
                                segs[:, 4 + k, 0, 2] = z00 + (z10 - z00) * t + lift_l
                                segs[:, 4 + k, 1, 0] = wx0 + t * 128.0
                                segs[:, 4 + k, 1, 1] = wy0 + 128.0
                                segs[:, 4 + k, 1, 2] = z01 + (z11 - z01) * t + lift_l
                            self._wpm_lines_cache = np.ascontiguousarray(segs.reshape(-1, 3))
                        else:
                            self._wpm_lines_cache = np.empty((0, 3), dtype=np.float32)

                    if len(self._wpm_lines_cache) > 0:
                        GL.glDisable(GL.GL_LIGHTING)
                        GL.glDisable(GL.GL_TEXTURE_2D)
                        GL.glEnable(GL.GL_BLEND)
                        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                        GL.glLineWidth(0.7)
                        GL.glColor4f(0.85, 0.95, 0.90, 0.16)
                        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                        if self._vbo_supported:
                            if self._wpm_lines_vbo is None:
                                wlvid, _ = self._upload_vbo_arrays(self._wpm_lines_cache)
                                self._wpm_lines_vbo = (wlvid, len(self._wpm_lines_cache))
                            wlvid, wln = self._wpm_lines_vbo
                            if wlvid > 0:
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, wlvid)
                                GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                                GL.glDrawArrays(GL.GL_LINES, 0, wln)
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                            else:
                                GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._wpm_lines_cache)
                                GL.glDrawArrays(GL.GL_LINES, 0, len(self._wpm_lines_cache))
                        else:
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._wpm_lines_cache)
                            GL.glDrawArrays(GL.GL_LINES, 0, len(self._wpm_lines_cache))
                        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 3. 魔兽原版 45 帧动态水波 3D 透明水面（Water00~Water44.blp 15 FPS 原地荡漾，不额外平移 UV）
        if (
            self._water_verts is not None
            and self._water_uvs is not None
            and self._water_cols is not None
            and len(self._water_verts) > 0
        ):
            if not self._water_timer.isActive():
                self._water_timer.start()
            GL.glEnable(GL.GL_LIGHTING)
            w_scale = 0.42 if self._light_preset == "night" else (0.78 if self._light_preset in ("dawn", "dusk") else 1.0)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.36 * w_scale, 0.40 * w_scale, 0.50 * w_scale, 1.0))
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.68 * w_scale, 0.72 * w_scale, 0.86 * w_scale, 1.0))
            GL.glNormal3f(0.0, 0.0, 1.0)
            GL.glDepthMask(GL.GL_FALSE)
            wtid = self._ensure_water_anim_textures()
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glBindTexture(GL.GL_TEXTURE_2D, wtid)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, self._water_verts)
            GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, self._water_uvs)
            GL.glColorPointer(4, GL.GL_FLOAT, 0, self._water_cols)
            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(self._water_verts))
            # 3b. 魔兽原版岸浪粒子贴图（向量化 NumPy 单次 glDrawArrays 批量渲染，告别 Python glBegin 循环）
            if self._shore_emitters:
                stid = self._ensure_shore_wave_texture()
                if stid:
                    t_sec = time.perf_counter() - self._anim_t0
                    em_arr = np.asarray(self._shore_emitters, dtype=np.float32)  # (M, 6)
                    mx = np.repeat(em_arr[:, 0], 2)
                    my = np.repeat(em_arr[:, 1], 2)
                    zw_f = np.repeat(em_arr[:, 2], 2)
                    nx_s = np.repeat(em_arr[:, 3], 2)
                    ny_s = np.repeat(em_arr[:, 4], 2)
                    ph = np.repeat(em_arr[:, 5], 2) + np.tile(np.array([0.0, 0.5], dtype=np.float32), len(em_arr))
                    life = (t_sec / 3.4 + ph) % 1.0
                    alpha = (np.sin(np.pi * life) ** 1.35) * (0.56 * w_scale)
                    keep = alpha >= 0.02
                    if np.any(keep):
                        mx, my, zw_f = mx[keep], my[keep], zw_f[keep]
                        nx_s, ny_s, life, alpha = nx_s[keep], ny_s[keep], life[keep], alpha[keep]
                        tx_s, ty_s = -ny_s, nx_s
                        drift = -26.0 + 34.0 * life
                        cx, cy = mx + nx_s * drift, my + ny_s * drift
                        hw = 48.0 + 18.0 * life
                        hh = 30.0 + 10.0 * life
                        p00 = np.stack([cx - tx_s * hw + nx_s * hh, cy - ty_s * hw + ny_s * hh, zw_f], axis=-1)
                        p10 = np.stack([cx + tx_s * hw + nx_s * hh, cy + ty_s * hw + ny_s * hh, zw_f], axis=-1)
                        p11 = np.stack([cx + tx_s * hw - nx_s * hh, cy + ty_s * hw - ny_s * hh, zw_f], axis=-1)
                        p01 = np.stack([cx - tx_s * hw - nx_s * hh, cy - ty_s * hw - ny_s * hh, zw_f], axis=-1)
                        sv = np.ascontiguousarray(np.stack([p00, p10, p11, p00, p11, p01], axis=1).reshape(-1, 3), dtype=np.float32)
                        suv = np.ascontiguousarray(
                            np.tile(np.array([[0, 0], [1, 0], [1, 1], [0, 0], [1, 1], [0, 1]], dtype=np.float32), (len(cx), 1)),
                            dtype=np.float32,
                        )
                        sc = np.empty((len(cx), 6, 4), dtype=np.float32)
                        sc[:, :, 0] = 0.90; sc[:, :, 1] = 0.94; sc[:, :, 2] = 1.0; sc[:, :, 3] = alpha[:, None]
                        sc = np.ascontiguousarray(sc.reshape(-1, 4), dtype=np.float32)
                        GL.glDisable(GL.GL_LIGHTING)
                        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, stid)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, sv)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, suv)
                        GL.glColorPointer(4, GL.GL_FLOAT, 0, sc)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(sv))
                        GL.glEnable(GL.GL_LIGHTING)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisable(GL.GL_TEXTURE_2D)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, amb_c)
            GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, diff_c)

        # 4. GPU 渲染所有真实 3D MDX 装饰物/可破坏物、单位模型与出生点
        self._draw_doodads_gl()
        self._draw_units_gl()

        # 5. 3D 区域矩形框 + 地形魔棒选区/粘贴预览 + 贴地笔刷圈 + 实时 GPU 天气粒子
        self._draw_regions_gl()
        self._draw_terrain_selection_gl()
        self._draw_brush_ring_gl()
        self._draw_weather_particles()
        GL.glPopAttrib()

        # 6. Qt 2D HUD 叠加层（相机角标、单位/区域名称标签、右下角交互小地图）
        self._paint_hud_overlay()
        dt_ms = (time.perf_counter() - _t_paint0) * 1000.0
        self._last_paint_ms = dt_ms if self._last_paint_ms <= 0.0 else (self._last_paint_ms * 0.7 + dt_ms * 0.3)

    def _get_doodad_textured_model(self, did: str, variation: int = 0) -> Optional[MdxTexturedModel]:
        if self._asset_loader is None or not did:
            return None
        meta = self._doodad_meta_map.get(did)
        if not meta:
            meta = self._asset_loader.get_doodad_catalog().get(did, {})
        mpath = meta.get("file", "")
        if not mpath:
            return None
        rep_tex: Optional[Dict[int, str]] = None
        tid_s = meta.get("tex_id", "")
        tfile = meta.get("tex_file", "")
        if tid_s and tfile:
            try:
                rep_tex = {int(tid_s): tfile}
            except ValueError:
                rep_tex = None
        return self._asset_loader.load_mdx_textured(mpath, variation=max(0, int(variation)), replaceable_tex=rep_tex)

    def _ensure_doodad_xyz(self) -> np.ndarray:
        """批量预计算全部装饰物世界坐标 (N, 3) float32（用于 0.1ms 级视锥裁剪、拾取与框选）。"""
        n = len(self._doodads)
        if not self._doodad_xyz_dirty and self._doodad_xyz is not None and len(self._doodad_xyz) == n:
            return self._doodad_xyz
        if n == 0 or self._w3e is None:
            self._doodad_xyz = np.empty((0, 3), dtype=np.float32)
            self._doodad_xyz_dirty = False
            return self._doodad_xyz
        w3e = self._w3e
        xs = np.fromiter((float(d.x) for d in self._doodads), dtype=np.float32, count=n)
        ys = np.fromiter((float(d.y) for d in self._doodads), dtype=np.float32, count=n)
        dzs = np.fromiter((float(d.z) for d in self._doodads), dtype=np.float32, count=n)
        if self._Z_grid is not None and self._Z_grid.shape == (w3e.grid_h, w3e.grid_w):
            gxf = np.clip((xs - np.float32(w3e.center_x)) * np.float32(1.0 / 128.0), 0.0, float(w3e.grid_w - 1))
            gyf = np.clip((ys - np.float32(w3e.center_y)) * np.float32(1.0 / 128.0), 0.0, float(w3e.grid_h - 1))
            ix0 = np.floor(gxf).astype(np.int32)
            iy0 = np.floor(gyf).astype(np.int32)
            ix1 = np.minimum(ix0 + 1, w3e.grid_w - 1)
            iy1 = np.minimum(iy0 + 1, w3e.grid_h - 1)
            fx = gxf - ix0
            fy = gyf - iy0
            Z = self._Z_grid
            z00 = Z[iy0, ix0]
            z10 = Z[iy0, ix1]
            z01 = Z[iy1, ix0]
            z11 = Z[iy1, ix1]
            gzs = ((z00 * (1.0 - fx) + z10 * fx) * (1.0 - fy) + (z01 * (1.0 - fx) + z11 * fx) * fy).astype(np.float32)
        else:
            gzs = np.array(
                [self.sample_ground_z(*w3e.world_to_grid(float(d.x), float(d.y))) for d in self._doodads],
                dtype=np.float32,
            )
        use_custom_z = (np.abs(dzs - gzs) > 1.5) & ((np.abs(dzs) > 1e-3) | (np.abs(gzs) < 1.5))
        rzs = np.where(use_custom_z, dzs, gzs).astype(np.float32)
        xyz = np.empty((n, 3), dtype=np.float32)
        xyz[:, 0] = xs
        xyz[:, 1] = ys
        xyz[:, 2] = rzs
        self._doodad_xyz = xyz
        self._doodad_xyz_dirty = False
        return xyz

    @staticmethod
    def _fallback_box_mesh() -> Tuple[np.ndarray, np.ndarray]:
        r0, h0 = 28.0, 72.0
        verts: List[Tuple[float, float, float]] = []
        norms: List[Tuple[float, float, float]] = []
        for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
            c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
            c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
            nx, ny, nz = (c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2
            inv_l = 1.0 / max(1e-6, math.sqrt(nx * nx + ny * ny + nz * nz))
            n_t = (nx * inv_l, ny * inv_l, nz * inv_l)
            verts.extend([(c0, s0, 0.0), (c1, s1, 0.0), (c1, s1, h0), (c0, s0, 0.0), (c1, s1, h0), (c0, s0, h0)])
            norms.extend([n_t] * 6)
        return np.asarray(verts, dtype=np.float32), np.asarray(norms, dtype=np.float32)

    def _ensure_doodad_batches(self) -> None:
        """按 2048 世界单位空间分块 + (纹理/混合/无光照) 材质合批静态装饰物，支持局部单块增量重建与 GPU VBO 缓存。"""
        if not self._doodad_batch_dirty:
            return
        dirty_chunks = self._doodad_dirty_chunks
        self._doodad_batch_dirty = False
        self._doodad_dirty_chunks = None

        if self._w3e is None or not self._doodads:
            self._release_all_doodad_vbos()
            return

        full_rebuild = (dirty_chunks is None) or (not self._doodad_chunk_map)
        if full_rebuild:
            self._release_all_doodad_vbos()
        else:
            for ck in dirty_chunks:
                old_entry = self._doodad_chunk_map.pop(ck, None)
                if old_entry is not None:
                    self._release_chunk_vbos(old_entry[1])

        xyz = self._ensure_doodad_xyz()
        hidden = self._hidden_scene_keys
        excluded = self._doodad_batch_excluded
        chunk_sz = 2048.0

        # 向量化计算每个装饰物所属分块坐标（11,733 个点仅需 ~0.15ms）
        cx_arr = np.floor(xyz[:, 0] * np.float32(1.0 / chunk_sz)).astype(np.int32)
        cy_arr = np.floor(xyz[:, 1] * np.float32(1.0 / chunk_sz)).astype(np.int32)

        chunk_groups: Dict[Tuple[int, int], Dict[Tuple[str, int], List[int]]] = {}
        chunk_bounds: Dict[Tuple[int, int], List[float]] = {}

        if full_rebuild:
            self._doodad_idx_chunk.clear()
            for idx, d in enumerate(self._doodads):
                ck = (int(cx_arr[idx]), int(cy_arr[idx]))
                self._doodad_idx_chunk[idx] = ck
                if idx in excluded:
                    continue
                if hidden:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in hidden:
                        continue
                wx = float(xyz[idx, 0])
                wy = float(xyz[idx, 1])
                wz = float(xyz[idx, 2])
                tkey = (d.type_id, max(0, int(d.variation)))
                chunk_groups.setdefault(ck, {}).setdefault(tkey, []).append(idx)
                b = chunk_bounds.get(ck)
                if b is None:
                    chunk_bounds[ck] = [wx, wy, wz, wx, wy, wz]
                else:
                    if wx < b[0]: b[0] = wx
                    if wy < b[1]: b[1] = wy
                    if wz < b[2]: b[2] = wz
                    if wx > b[3]: b[3] = wx
                    if wy > b[4]: b[4] = wy
                    if wz > b[5]: b[5] = wz
        else:
            assert dirty_chunks is not None
            # 仅筛选落入 dirty_chunks 的索引（NumPy 布尔掩码极速过滤）
            in_dirty = np.zeros(len(self._doodads), dtype=bool)
            for dcx, dcy in dirty_chunks:
                in_dirty |= (cx_arr == dcx) & (cy_arr == dcy)
            cand_idxs = np.flatnonzero(in_dirty)
            for ci in cand_idxs:
                idx = int(ci)
                ck = (int(cx_arr[idx]), int(cy_arr[idx]))
                self._doodad_idx_chunk[idx] = ck
                if idx in excluded:
                    continue
                d = self._doodads[idx]
                if hidden:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in hidden:
                        continue
                wx = float(xyz[idx, 0])
                wy = float(xyz[idx, 1])
                wz = float(xyz[idx, 2])
                tkey = (d.type_id, max(0, int(d.variation)))
                chunk_groups.setdefault(ck, {}).setdefault(tkey, []).append(idx)
                b = chunk_bounds.get(ck)
                if b is None:
                    chunk_bounds[ck] = [wx, wy, wz, wx, wy, wz]
                else:
                    if wx < b[0]: b[0] = wx
                    if wy < b[1]: b[1] = wy
                    if wz < b[2]: b[2] = wz
                    if wx > b[3]: b[3] = wx
                    if wy > b[4]: b[4] = wy
                    if wz > b[5]: b[5] = wz

        if chunk_groups:
            fb_v, fb_n = self._fallback_box_mesh()
            for ck, tmap in chunk_groups.items():
                mat_accum: Dict[Tuple[int, int, bool, float], Tuple[List[np.ndarray], List[np.ndarray], List[np.ndarray]]] = {}
                max_rad = 180.0
                for (did, var), idxs in tmap.items():
                    cached_pose = self._doodad_rest_pose_cache.get((did, var))
                    if cached_pose is None:
                        mdl = self._get_doodad_textured_model(did, var)
                        posed = mdl.evaluate_pose(0.0, alternate=False) if mdl is not None else []
                        cached_pose = (mdl, posed)
                        self._doodad_rest_pose_cache[(did, var)] = cached_pose
                    mdl, posed_geos = cached_pose

                    k = len(idxs)
                    idx_arr = np.asarray(idxs, dtype=np.int32)
                    tx = xyz[idx_arr, 0]
                    ty = xyz[idx_arr, 1]
                    tz = xyz[idx_arr, 2]
                    ang_rad = np.fromiter(
                        (math.radians(float(self._doodads[i].angle_deg)) for i in idxs),
                        dtype=np.float32,
                        count=k,
                    )
                    ca = np.cos(ang_rad)[:, None]
                    sa = np.sin(ang_rad)[:, None]
                    sx = np.fromiter(
                        (max(0.2, min(4.0, float(self._doodads[i].scale_x or 1.0))) for i in idxs),
                        dtype=np.float32,
                        count=k,
                    )[:, None]
                    sy = np.fromiter(
                        (max(0.2, min(4.0, float(self._doodads[i].scale_y or 1.0))) for i in idxs),
                        dtype=np.float32,
                        count=k,
                    )[:, None]
                    sz = np.fromiter(
                        (max(0.2, min(4.0, float(self._doodads[i].scale_z or 1.0))) for i in idxs),
                        dtype=np.float32,
                        count=k,
                    )[:, None]
                    max_sc = float(max(float(sx.max()), float(sy.max()), float(sz.max())))
                    if mdl is not None:
                        max_rad = max(max_rad, float(mdl.radius) * max_sc + 80.0)

                    if mdl is not None and posed_geos:
                        for geo, v_arr, n_arr, g_alpha in posed_geos:
                            nv = len(v_arr)
                            if nv == 0:
                                continue
                            tid = self._get_unit_gl_tex(geo.tex_path, "") if geo.tex_path else 0
                            mkey = (tid, int(geo.filter_mode), bool(geo.unshaded), round(float(g_alpha), 2))
                            vx = v_arr[:, 0][None, :] * sx
                            vy = v_arr[:, 1][None, :] * sy
                            vz = v_arr[:, 2][None, :] * sz
                            out_v = np.empty((k, nv, 3), dtype=np.float32)
                            out_v[:, :, 0] = vx * ca - vy * sa + tx[:, None]
                            out_v[:, :, 1] = vx * sa + vy * ca + ty[:, None]
                            out_v[:, :, 2] = vz + tz[:, None]

                            nx0 = n_arr[:, 0][None, :]
                            ny0 = n_arr[:, 1][None, :]
                            out_n = np.empty((k, nv, 3), dtype=np.float32)
                            out_n[:, :, 0] = nx0 * ca - ny0 * sa
                            out_n[:, :, 1] = nx0 * sa + ny0 * ca
                            out_n[:, :, 2] = n_arr[:, 2][None, :]

                            bucket = mat_accum.setdefault(mkey, ([], [], []))
                            bucket[0].append(out_v.reshape(-1, 3))
                            bucket[1].append(out_n.reshape(-1, 3))
                            if tid:
                                bucket[2].append(np.tile(geo.uvs, (k, 1)))
                    else:
                        nv = len(fb_v)
                        vx = fb_v[:, 0][None, :] * sx
                        vy = fb_v[:, 1][None, :] * sy
                        vz = fb_v[:, 2][None, :] * sz
                        out_v = np.empty((k, nv, 3), dtype=np.float32)
                        out_v[:, :, 0] = vx * ca - vy * sa + tx[:, None]
                        out_v[:, :, 1] = vx * sa + vy * ca + ty[:, None]
                        out_v[:, :, 2] = vz + tz[:, None]
                        nx0 = fb_n[:, 0][None, :]
                        ny0 = fb_n[:, 1][None, :]
                        out_n = np.empty((k, nv, 3), dtype=np.float32)
                        out_n[:, :, 0] = nx0 * ca - ny0 * sa
                        out_n[:, :, 1] = nx0 * sa + ny0 * ca
                        out_n[:, :, 2] = fb_n[:, 2][None, :]
                        mkey = (0, 0, False, 1.0)
                        bucket = mat_accum.setdefault(mkey, ([], [], []))
                        bucket[0].append(out_v.reshape(-1, 3))
                        bucket[1].append(out_n.reshape(-1, 3))

                batches: List[List] = []
                for (tid, fmode, unshaded, g_alpha), (v_l, n_l, uv_l) in sorted(
                    mat_accum.items(), key=lambda kv: (kv[0][2], kv[0][1], kv[0][0], kv[0][3])
                ):
                    va = v_l[0] if len(v_l) == 1 else np.concatenate(v_l, axis=0)
                    na = n_l[0] if len(n_l) == 1 else np.concatenate(n_l, axis=0)
                    uva: Optional[np.ndarray] = None
                    if tid and uv_l:
                        uva = uv_l[0] if len(uv_l) == 1 else np.concatenate(uv_l, axis=0)
                    # [tid, fmode, unshaded, g_alpha, va, na, uva, vbo_info]
                    batches.append([tid, fmode, unshaded, g_alpha, va, na, uva, None])

                if batches:
                    b = chunk_bounds[ck]
                    x0, y0, z0 = b[0] - max_rad, b[1] - max_rad, b[2] - 60.0
                    x1, y1, z1 = b[3] + max_rad, b[4] + max_rad, b[5] + max_rad + 220.0
                    c8 = np.array(
                        [
                            [x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0],
                            [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1],
                        ],
                        dtype=np.float32,
                    )
                    self._doodad_chunk_map[ck] = (c8, batches)

        self._doodad_chunks = list(self._doodad_chunk_map.values())
        if self._doodad_chunks:
            self._doodad_chunk_corners = np.concatenate([c[0] for c in self._doodad_chunks], axis=0)
        else:
            self._doodad_chunk_corners = None

    def _draw_doodads_gl(self) -> None:
        if self._w3e is None:
            return
        has_ghost = (
            self._tool == "place_doodad"
            and self._doodad_place_mode == "single"
            and self._hover_grid is not None
            and 0.0 <= self._hover_grid[0] <= self._w3e.grid_w - 1
            and 0.0 <= self._hover_grid[1] <= self._w3e.grid_h - 1
        )
        if not self._doodads and not has_ghost:
            return
        vw, vh = max(1, self.width()), max(1, self.height())
        GL.glEnable(GL.GL_LIGHTING)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.36, 0.39, 0.44, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.76, 0.78, 0.80, 1.0))

        # 1. 高速绘制所有静态装饰物分块（空间视锥裁剪 + 材质合批 + GPU VBO 零拷贝驻留显存）
        self._ensure_doodad_batches()
        if self._doodad_chunks and self._doodad_chunk_corners is not None:
            sx, sy, cz = self._project_world_batch(self._doodad_chunk_corners)
            num_c = len(self._doodad_chunks)
            sx8 = sx.reshape(num_c, 8)
            sy8 = sy.reshape(num_c, 8)
            cz8 = cz.reshape(num_c, 8)
            in_front = np.any(cz8 > 25.0, axis=1)
            straddle = np.any(cz8 <= 25.0, axis=1)
            pad = 240.0
            in_rect = (
                (sx8.max(axis=1) >= -pad)
                & (sx8.min(axis=1) <= vw + pad)
                & (sy8.max(axis=1) >= -pad)
                & (sy8.min(axis=1) <= vh + pad)
            )
            vis_mask = in_front & (straddle | in_rect)
            vis_idxs = np.flatnonzero(vis_mask)

            if len(vis_idxs) > 0:
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
                cur_unshaded: Optional[bool] = None
                cur_filter: Optional[int] = None
                cur_tid: int = -1
                cur_uv_on: bool = False
                vbo_ok = self._vbo_supported
                cur_vbo: int = -1

                for ci in vis_idxs:
                    for batch in self._doodad_chunks[int(ci)][1]:
                        tid, fmode, unshaded, g_alpha, va, na, uva, vbo_info = batch
                        if vbo_ok and vbo_info is None and va is not None and len(va) > 0:
                            vid, offs = self._upload_vbo_arrays(va, na, uva if tid else None)
                            if vid > 0:
                                vbo_info = (vid, len(va), offs[1], offs[2])
                                batch[7] = vbo_info
                                # 顶点已安全驻留 GPU 显存，释放数百 MB CPU 数组
                                batch[4] = None
                                batch[5] = None
                                batch[6] = None
                                va = na = uva = None

                        if unshaded != cur_unshaded:
                            if unshaded:
                                GL.glDisable(GL.GL_LIGHTING)
                            else:
                                GL.glEnable(GL.GL_LIGHTING)
                            cur_unshaded = unshaded
                        if fmode != cur_filter:
                            if fmode == 1:
                                GL.glEnable(GL.GL_ALPHA_TEST)
                                GL.glAlphaFunc(GL.GL_GREATER, 0.45)
                                GL.glDisable(GL.GL_BLEND)
                            elif fmode == 2:
                                GL.glEnable(GL.GL_ALPHA_TEST)
                                GL.glAlphaFunc(GL.GL_GREATER, 0.05)
                                GL.glEnable(GL.GL_BLEND)
                                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                            else:
                                GL.glDisable(GL.GL_ALPHA_TEST)
                                GL.glDisable(GL.GL_BLEND)
                            cur_filter = fmode

                        if vbo_info is not None:
                            vid, n_verts, n_off, uv_off = vbo_info
                            if vid != cur_vbo:
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, vid)
                                cur_vbo = vid
                            if tid and uv_off >= 0:
                                if not cur_uv_on:
                                    GL.glEnable(GL.GL_TEXTURE_2D)
                                    GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                                    cur_uv_on = True
                                if tid != cur_tid:
                                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                                    cur_tid = tid
                                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, ctypes.c_void_p(uv_off))
                                GL.glColor4f(1.0, 1.0, 1.0, g_alpha)
                            else:
                                if cur_uv_on:
                                    GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                                    GL.glDisable(GL.GL_TEXTURE_2D)
                                    cur_uv_on = False
                                    cur_tid = 0
                                GL.glColor4f(0.45, 0.62, 0.38, g_alpha)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, ctypes.c_void_p(0))
                            GL.glNormalPointer(GL.GL_FLOAT, 0, ctypes.c_void_p(n_off))
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, n_verts)
                        elif va is not None:
                            if vbo_ok and cur_vbo != 0:
                                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                                cur_vbo = 0
                            if tid and uva is not None:
                                if not cur_uv_on:
                                    GL.glEnable(GL.GL_TEXTURE_2D)
                                    GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                                    cur_uv_on = True
                                if tid != cur_tid:
                                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                                    cur_tid = tid
                                GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, uva)
                                GL.glColor4f(1.0, 1.0, 1.0, g_alpha)
                            else:
                                if cur_uv_on:
                                    GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                                    GL.glDisable(GL.GL_TEXTURE_2D)
                                    cur_uv_on = False
                                    cur_tid = 0
                                GL.glColor4f(0.45, 0.62, 0.38, g_alpha)
                            GL.glVertexPointer(3, GL.GL_FLOAT, 0, va)
                            GL.glNormalPointer(GL.GL_FLOAT, 0, na)
                            GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(va))

                if vbo_ok and cur_vbo != 0:
                    GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
                if cur_uv_on:
                    GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    GL.glDisable(GL.GL_TEXTURE_2D)
                GL.glEnable(GL.GL_LIGHTING)
                GL.glEnable(GL.GL_BLEND)
                GL.glDisable(GL.GL_ALPHA_TEST)
                GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 2. 动态绘制当前正在拖拽的少量装饰物（带绿色选中光圈）
        anim_time_ms = 0.0
        pose_cache: Dict[Tuple[int, bool, int], List] = {}
        if self._doodad_batch_excluded:
            anim_time_ms = (time.perf_counter() - self._anim_t0) * 1000.0
            for idx in sorted(self._doodad_batch_excluded):
                if not (0 <= idx < len(self._doodads)):
                    continue
                d = self._doodads[idx]
                if self._hidden_scene_keys:
                    dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                    if dkey in self._hidden_scene_keys:
                        continue
                self._draw_single_doodad_gl(d, idx, anim_time_ms, is_sel=True, ghost_alpha=1.0, pose_cache=pose_cache)

        # 2b. 仅点选/框选（未拖拽）的装饰物保留在静态 VBO 中，直接零开销叠加绿色选中光圈/高亮标记
        static_sel = (
            self._selected_doodad_idxs - self._doodad_batch_excluded
            if self._doodad_batch_excluded
            else self._selected_doodad_idxs
        )
        if static_sel:
            xyz = self._ensure_doodad_xyz()
            valid_sel = [i for i in static_sel if 0 <= i < len(xyz)]
            if valid_sel:
                GL.glDisable(GL.GL_LIGHTING)
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                if len(valid_sel) <= 200:
                    GL.glLineWidth(2.4)
                    GL.glColor4f(0.20, 0.92, 0.56, 1.0)
                    for idx in valid_sel:
                        d = self._doodads[idx]
                        if self._hidden_scene_keys:
                            dkey = f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}"
                            if dkey in self._hidden_scene_keys:
                                continue
                        sx_d = max(0.2, min(4.0, float(d.scale_x or 1.0)))
                        sy_d = max(0.2, min(4.0, float(d.scale_y or 1.0)))
                        cached = self._doodad_rest_pose_cache.get((d.type_id, max(0, int(d.variation))))
                        mdl = cached[0] if cached is not None else None
                        rad = (float(mdl.radius) if mdl is not None else 42.0) * max(sx_d, sy_d) * 1.1
                        wx_d, wy_d, wz_d = float(xyz[idx, 0]), float(xyz[idx, 1]), float(xyz[idx, 2]) + 3.0
                        GL.glPushMatrix()
                        GL.glTranslatef(wx_d, wy_d, wz_d)
                        GL.glBegin(GL.GL_LINE_LOOP)
                        for s in range(24):
                            a = 2.0 * math.pi * s / 24
                            GL.glVertex3f(math.cos(a) * rad, math.sin(a) * rad, 0.0)
                        GL.glEnd()
                        GL.glPopMatrix()
                else:
                    sel_arr = np.asarray(valid_sel, dtype=np.int32)
                    GL.glPointSize(7.0)
                    GL.glColor4f(0.20, 0.92, 0.56, 1.0)
                    pts_sel = xyz[sel_arr].copy()
                    pts_sel[:, 2] += 18.0
                    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, pts_sel)
                    GL.glDrawArrays(GL.GL_POINTS, 0, len(pts_sel))
                    GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnable(GL.GL_LIGHTING)

        # 3. 摆放虚影预览
        if has_ghost and self._hover_grid is not None:
            if anim_time_ms == 0.0:
                anim_time_ms = (time.perf_counter() - self._anim_t0) * 1000.0
            gx, gy = self._hover_grid
            wx, wy = self._w3e.grid_to_world(gx, gy)
            p_did, p_var, p_ang, p_sc = self._place_doodad_preview
            ghost_d = PlacedDoodad(
                type_id=p_did, variation=p_var, x=wx, y=wy, z=0.0,
                angle_deg=p_ang, scale_x=p_sc, scale_y=p_sc, scale_z=p_sc, creation_id=0,
            )
            self._draw_single_doodad_gl(ghost_d, -1, anim_time_ms, is_sel=False, ghost_alpha=0.55, pose_cache=pose_cache)

    def _draw_single_doodad_gl(
        self,
        d: PlacedDoodad,
        idx: int,
        anim_time_ms: float,
        is_sel: bool = False,
        ghost_alpha: float = 1.0,
        pose_cache: Optional[Dict[Tuple[int, bool, int], List]] = None,
    ) -> None:
        assert self._w3e is not None
        is_ghost = ghost_alpha < 0.99
        gx, gy = self._w3e.world_to_grid(d.x, d.y)
        gz = self.sample_ground_z(gx, gy)
        rz = float(d.z) if (not is_ghost and abs(float(d.z) - gz) > 1.5 and (abs(float(d.z)) > 1e-3 or abs(gz) < 1.5)) else gz
        sx = max(0.2, min(4.0, float(d.scale_x or 1.0)))
        sy = max(0.2, min(4.0, float(d.scale_y or 1.0)))
        sz = max(0.2, min(4.0, float(d.scale_z or 1.0)))
        mdl = self._get_doodad_textured_model(d.type_id, d.variation)
        rad = (mdl.radius * max(sx, sy)) if mdl is not None else 42.0 * max(sx, sy)

        if is_sel or is_ghost:
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glPushMatrix()
            GL.glTranslatef(d.x, d.y, gz + 3.0)
            GL.glLineWidth(2.4)
            GL.glColor4f(0.98, 0.84, 0.16, 0.92) if is_ghost else GL.glColor4f(0.20, 0.92, 0.56, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(28):
                a = 2.0 * math.pi * s / 28
                GL.glVertex3f(math.cos(a) * rad * 1.1, math.sin(a) * rad * 1.1, 0.0)
            GL.glEnd()
            GL.glPopMatrix()
            GL.glEnable(GL.GL_LIGHTING)

        GL.glPushMatrix()
        GL.glTranslatef(d.x, d.y, rz)
        GL.glRotatef(float(d.angle_deg), 0.0, 0.0, 1.0)
        GL.glScalef(sx, sy, sz)
        if mdl is not None:
            bucket = 0 if is_ghost else ((d.creation_id or (idx + 1)) % 8)
            ckey = (id(mdl), False, bucket)
            if pose_cache is not None and ckey in pose_cache:
                posed_geos = pose_cache[ckey]
            else:
                posed_geos = mdl.evaluate_pose(anim_time_ms + bucket * 165.0, alternate=False)
                if pose_cache is not None:
                    pose_cache[ckey] = posed_geos
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
            if is_ghost:
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
                GL.glDepthMask(GL.GL_TRUE)
                GL.glDisable(GL.GL_TEXTURE_2D)
                for _g, v_arr, n_arr, _ga in posed_geos:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)

            tint_r, tint_g, tint_b = (0.86, 0.98, 0.92) if is_ghost else (1.0, 1.0, 1.0)
            for geo, v_arr, n_arr, g_alpha in posed_geos:
                eff_a = g_alpha * ghost_alpha
                if geo.unshaded:
                    GL.glDisable(GL.GL_LIGHTING)
                else:
                    GL.glEnable(GL.GL_LIGHTING)
                if is_ghost:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.35)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                elif geo.filter_mode == 1:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.45)
                    GL.glDisable(GL.GL_BLEND)
                elif geo.filter_mode == 2:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.05)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                else:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glDisable(GL.GL_BLEND)

                tid = self._get_unit_gl_tex(geo.tex_path, "") if geo.tex_path else 0
                if tid:
                    GL.glEnable(GL.GL_TEXTURE_2D)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                    GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, geo.uvs)
                    GL.glColor4f(tint_r, tint_g, tint_b, eff_a)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                    GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                    GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                    GL.glDisable(GL.GL_TEXTURE_2D)
                else:
                    GL.glDisable(GL.GL_TEXTURE_2D)
                    GL.glColor4f(0.45 * tint_r, 0.62 * tint_g, 0.38 * tint_b, eff_a)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisable(GL.GL_ALPHA_TEST)
        else:
            GL.glColor4f(0.28, 0.68, 0.36, ghost_alpha)
            r0, h0 = 28.0, 72.0
            GL.glBegin(GL.GL_QUADS)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
                c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
                GL.glNormal3f((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2)
                GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(c1, s1, h0); GL.glVertex3f(c0, s0, h0)
            GL.glEnd()
        GL.glPopMatrix()

    def _draw_units_gl(self) -> None:
        if self._w3e is None:
            return
        has_ghost = (
            self._tool == "place_unit"
            and self._hover_grid is not None
            and 0.0 <= self._hover_grid[0] <= self._w3e.grid_w - 1
            and 0.0 <= self._hover_grid[1] <= self._w3e.grid_h - 1
        )
        if not self._units and not has_ghost:
            return
        if self._has_animated_units() and not self._water_timer.isActive():
            self._water_timer.start()
        anim_time_ms = (time.perf_counter() - self._anim_t0) * 1000.0
        anim_props_map = self._asset_loader.get_unit_anim_props() if self._asset_loader is not None else {}
        pose_cache: Dict[Tuple[int, bool, int], List] = {}
        vw, vh = max(1, self.width()), max(1, self.height())

        GL.glEnable(GL.GL_LIGHTING)
        # 对齐 WE DNCLordaeronUnit：单位模型使用独立明亮中性光照
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_AMBIENT, (0.42, 0.44, 0.48, 1.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.78, 0.78, 0.80, 1.0))
        for idx, u in enumerate(self._units):
            ukey = f"unit:{u.creation_id if u.creation_id > 0 else idx + 1}"
            if ukey in self._hidden_scene_keys:
                continue
            gx, gy = self._w3e.world_to_grid(u.x, u.y)
            gz = self.sample_ground_z(gx, gy)
            proj = self.project_world(u.x, u.y, gz + 40.0)
            if proj is None or not (-220.0 <= proj[0] <= vw + 220.0 and -220.0 <= proj[1] <= vh + 220.0):
                continue
            is_sel = (idx == self._selected_unit_idx) or (idx in self._selected_unit_idxs)
            self._draw_single_unit_gl(
                u, idx, anim_time_ms, anim_props_map, is_sel=is_sel, ghost_alpha=1.0, pose_cache=pose_cache
            )
        if has_ghost and self._hover_grid is not None:
            gx, gy = self._hover_grid
            wx, wy = self._w3e.grid_to_world(gx, gy)
            p_uid, p_owner, p_ang, p_sc = self._place_preview
            ghost_u = PlacedUnit(
                type_id=p_uid, x=wx, y=wy, z=0.0, angle_deg=p_ang, scale=p_sc, player=p_owner, creation_id=0
            )
            self._draw_single_unit_gl(
                ghost_u, -1, anim_time_ms, anim_props_map, is_sel=False, ghost_alpha=0.55, pose_cache=pose_cache
            )

    def _draw_single_unit_gl(
        self,
        u: PlacedUnit,
        idx: int,
        anim_time_ms: float,
        anim_props_map: Dict[str, str],
        is_sel: bool = False,
        ghost_alpha: float = 1.0,
        pose_cache: Optional[Dict[Tuple[int, bool, int], List]] = None,
    ) -> None:
        assert self._w3e is not None
        is_ghost = ghost_alpha < 0.99
        gx, gy = self._w3e.world_to_grid(u.x, u.y)
        gz = self.sample_ground_z(gx, gy)
        rz = float(u.z) if (not is_ghost and abs(float(u.z) - gz) > 1.5 and (abs(float(u.z)) > 1e-3 or abs(gz) < 1.5)) else gz
        owner_hex = OWNER_COLOR_MAP.get(u.player, "#F59E0B")
        or_r, or_g, or_b = _hex_to_rgb_f(owner_hex)

        if u.type_id == "sloc":
            # 金色 3D 菱形出生点信标
            GL.glDisable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glPushMatrix()
            GL.glTranslatef(u.x, u.y, gz + 35.0)
            GL.glColor4f(1.0, 0.85, 0.15, 0.92 * ghost_alpha)
            r_s = 42.0
            GL.glBegin(GL.GL_TRIANGLES)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r_s, math.sin(math.radians(a0)) * r_s
                c1, s1 = math.cos(math.radians(a1)) * r_s, math.sin(math.radians(a1)) * r_s
                GL.glVertex3f(0, 0, 55.0); GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(0, 0, -30.0); GL.glVertex3f(c1, s1, 0); GL.glVertex3f(c0, s0, 0)
            GL.glEnd()
            GL.glPopMatrix()
            GL.glEnable(GL.GL_LIGHTING)
            return

        meta = self._unit_meta_map.get(u.type_id, {})
        model_path = meta.get("file", "")
        try:
            base_sc = max(0.35, min(3.0, float(meta.get("model_scale", "1.0") or 1.0)))
        except ValueError:
            base_sc = 1.0
        sc = max(0.3, min(3.5, float(u.scale or 1.0))) * base_sc

        mdl = self._get_unit_textured_model(model_path)
        rad = mdl.radius * sc if mdl is not None else 42.0 * sc

        # 地面投影阴影 + 选中/摆放预览光环 + 朝向箭头
        GL.glDisable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glPushMatrix()
        GL.glTranslatef(u.x, u.y, gz + 2.5)
        GL.glColor4f(0.03, 0.05, 0.08, 0.45 * ghost_alpha)
        GL.glBegin(GL.GL_TRIANGLE_FAN)
        GL.glVertex3f(0, 0, 0)
        for s in range(17):
            a = 2.0 * math.pi * s / 16
            GL.glVertex3f(math.cos(a) * rad * 0.9, math.sin(a) * rad * 0.9, 0)
        GL.glEnd()
        if is_sel or is_ghost:
            GL.glLineWidth(2.4)
            if is_ghost:
                GL.glColor4f(0.98, 0.84, 0.16, 0.92)
            else:
                GL.glColor4f(0.20, 0.92, 0.56, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(28):
                a = 2.0 * math.pi * s / 28
                GL.glVertex3f(math.cos(a) * rad * 1.15, math.sin(a) * rad * 1.15, 3.0)
            GL.glEnd()
            ang = math.radians(u.angle_deg)
            GL.glColor4f(0.98, 0.80, 0.10, 1.0)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(0, 0, 8.0)
            GL.glVertex3f(math.cos(ang) * rad * 1.65, math.sin(ang) * rad * 1.65, 8.0)
            GL.glEnd()
        GL.glPopMatrix()
        GL.glEnable(GL.GL_LIGHTING)

        # 3D 单位主体（优先 GPU 绘制真实 MDX 骨骼蒙皮 Stand 动画网格；虚影使用双遍深度预写避免内部重影）
        GL.glPushMatrix()
        GL.glTranslatef(u.x, u.y, rz)
        GL.glRotatef(float(u.angle_deg), 0.0, 0.0, 1.0)
        GL.glScalef(sc, sc, sc)
        if mdl is not None:
            aprops = meta.get("anim_props", "")
            if not aprops:
                pid = meta.get("parent_id", "") or u.type_id
                aprops = anim_props_map.get(u.type_id, "") or anim_props_map.get(pid, "")
            use_alt = "alternate" in aprops
            bucket = 0 if is_ghost else ((u.creation_id or (idx + 1)) % 8)
            ckey = (id(mdl), use_alt, bucket)
            if pose_cache is not None and ckey in pose_cache:
                posed_geos = pose_cache[ckey]
            else:
                posed_geos = mdl.evaluate_pose(anim_time_ms + bucket * 165.0, alternate=use_alt)
                if pose_cache is not None:
                    pose_cache[ckey] = posed_geos

            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glEnableClientState(GL.GL_NORMAL_ARRAY)

            if is_ghost:
                # 虚影第一遍：仅写深度缓冲（避免半透明模型内部自叠重影，呈现干净的 WE 半透明虚影）
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
                GL.glDepthMask(GL.GL_TRUE)
                GL.glDisable(GL.GL_TEXTURE_2D)
                for _geo, v_arr, n_arr, _ga in posed_geos:
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)

            tint_r, tint_g, tint_b = (0.88, 0.96, 1.0) if is_ghost else (1.0, 1.0, 1.0)
            for geo, v_arr, n_arr, g_alpha in posed_geos:
                eff_a = g_alpha * ghost_alpha
                if geo.unshaded:
                    GL.glDisable(GL.GL_LIGHTING)
                else:
                    GL.glEnable(GL.GL_LIGHTING)

                if is_ghost:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                elif geo.filter_mode == 1:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.50)
                    GL.glDisable(GL.GL_BLEND)
                elif geo.filter_mode == 2 and not geo.has_team_layer:
                    GL.glEnable(GL.GL_ALPHA_TEST)
                    GL.glAlphaFunc(GL.GL_GREATER, 0.05)
                    GL.glEnable(GL.GL_BLEND)
                    GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                else:
                    GL.glDisable(GL.GL_ALPHA_TEST)
                    if eff_a < 0.99:
                        GL.glEnable(GL.GL_BLEND)
                        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
                    else:
                        GL.glDisable(GL.GL_BLEND)

                if geo.is_team_color:
                    GL.glDisable(GL.GL_TEXTURE_2D)
                    GL.glColor4f(or_r * tint_r, or_g * tint_g, or_b * tint_b, eff_a)
                    GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                    GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                    GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                else:
                    tid = self._get_unit_gl_tex(geo.tex_path, owner_hex if geo.has_team_layer else "")
                    if tid:
                        GL.glEnable(GL.GL_TEXTURE_2D)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, tid)
                        GL.glEnableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                        GL.glTexCoordPointer(2, GL.GL_FLOAT, 0, geo.uvs)
                        GL.glColor4f(tint_r, tint_g, tint_b, eff_a)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                        GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
                        GL.glDisableClientState(GL.GL_TEXTURE_COORD_ARRAY)
                        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
                        GL.glDisable(GL.GL_TEXTURE_2D)
                    else:
                        GL.glDisable(GL.GL_TEXTURE_2D)
                        GL.glColor4f(0.72 * tint_r, 0.72 * tint_g, 0.72 * tint_b, eff_a)
                        GL.glVertexPointer(3, GL.GL_FLOAT, 0, v_arr)
                        GL.glNormalPointer(GL.GL_FLOAT, 0, n_arr)
                        GL.glDrawArrays(GL.GL_TRIANGLES, 0, len(v_arr))
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_BLEND)
            GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glDisable(GL.GL_ALPHA_TEST)
        else:
            # 无模型兜底：立体队伍色棱柱
            if is_ghost:
                GL.glEnable(GL.GL_BLEND)
                GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glColor4f(or_r, or_g, or_b, ghost_alpha)
            r0, h0 = 32.0, 78.0
            GL.glBegin(GL.GL_QUADS)
            for a0, a1 in ((0, 90), (90, 180), (180, 270), (270, 360)):
                c0, s0 = math.cos(math.radians(a0)) * r0, math.sin(math.radians(a0)) * r0
                c1, s1 = math.cos(math.radians(a1)) * r0, math.sin(math.radians(a1)) * r0
                GL.glNormal3f((c0 + c1) * 0.5, (s0 + s1) * 0.5, 0.2)
                GL.glVertex3f(c0, s0, 0); GL.glVertex3f(c1, s1, 0)
                GL.glVertex3f(c1, s1, h0); GL.glVertex3f(c0, s0, h0)
            GL.glEnd()
        GL.glPopMatrix()

    def _draw_regions_gl(self) -> None:
        if self._w3e is None:
            return
        GL.glDisable(GL.GL_LIGHTING)
        for idx, r in enumerate(self._regions):
            is_sel = idx == self._selected_region_idx
            GL.glLineWidth(2.6 if is_sel else 1.8)
            if is_sel:
                GL.glColor4f(0.98, 0.80, 0.10, 1.0)
            else:
                GL.glColor4f(r.color_rgb[0] / 255.0, r.color_rgb[1] / 255.0, r.color_rgb[2] / 255.0, 0.92)
            corners = [(r.left, r.bottom), (r.right, r.bottom), (r.right, r.top), (r.left, r.top)]
            GL.glBegin(GL.GL_LINE_LOOP)
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(5):
                    t = s / 5.0
                    wx, wy = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    gx, gy = self._w3e.world_to_grid(wx, wy)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(gx, gy) + 12.0)
            GL.glEnd()

        if self._region_drag is not None:
            (g0x, g0y), (g1x, g1y) = self._region_drag
            w0x, w0y = self._w3e.grid_to_world(min(g0x, g1x), min(g0y, g1y))
            w1x, w1y = self._w3e.grid_to_world(max(g0x, g1x), max(g0y, g1y))
            GL.glLineWidth(2.2)
            GL.glColor4f(0.22, 0.74, 0.97, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for wx, wy in ((w0x, w0y), (w1x, w0y), (w1x, w1y), (w0x, w1y)):
                gx, gy = self._w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx, gy) + 14.0)
            GL.glEnd()

    def _draw_terrain_selection_gl(self) -> None:
        if self._w3e is None:
            return
        if (
            not self._terrain_sel_verts
            and self._terrain_sel_drag is None
            and not self._terrain_lasso_pts
            and not self._terrain_paste_active
        ):
            return

        w3e = self._w3e
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_TEXTURE_2D)
        GL.glEnable(GL.GL_BLEND)
        GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDepthMask(GL.GL_FALSE)

        def _draw_vert_mask(
            verts: Set[Tuple[int, int]],
            fill_rgba: Tuple[float, float, float, float],
            edge_rgba: Tuple[float, float, float, float],
            z_off: float,
        ) -> None:
            if not verts:
                return
            half = 62.0
            # NumPy 向量化批量绘制选区填充 + 外轮廓边，替代每帧最多 6.4 万次 Python glVertex3f 调用
            pts_list = [(gx, gy) for (gx, gy) in verts if w3e.in_bounds(gx, gy)]
            if not pts_list:
                return
            arr = np.asarray(pts_list, dtype=np.int32)
            gxs = arr[:, 0]
            gys = arr[:, 1]
            wxs = w3e.center_x + gxs.astype(np.float32) * 128.0
            wys = w3e.center_y + gys.astype(np.float32) * 128.0
            if self._Z_grid is not None and self._Z_grid.shape == (w3e.grid_h, w3e.grid_w):
                gzs = self._Z_grid[gys, gxs].astype(np.float32) + float(z_off)
            else:
                gzs = np.array([self.sample_ground_z(int(gx), int(gy)) + z_off for gx, gy in pts_list], dtype=np.float32)

            n = len(pts_list)
            q_verts = np.empty((n * 4, 3), dtype=np.float32)
            q_verts[0::4, 0] = wxs - half
            q_verts[0::4, 1] = wys - half
            q_verts[0::4, 2] = gzs
            q_verts[1::4, 0] = wxs + half
            q_verts[1::4, 1] = wys - half
            q_verts[1::4, 2] = gzs
            q_verts[2::4, 0] = wxs + half
            q_verts[2::4, 1] = wys + half
            q_verts[2::4, 2] = gzs
            q_verts[3::4, 0] = wxs - half
            q_verts[3::4, 1] = wys + half
            q_verts[3::4, 2] = gzs

            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glColor4f(*fill_rgba)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, q_verts)
            GL.glDrawArrays(GL.GL_QUADS, 0, n * 4)

            # 仅绘制选区外轮廓边（魔棒边界效果）
            mask = np.zeros((w3e.grid_h, w3e.grid_w), dtype=np.bool_)
            mask[gys, gxs] = True
            gz_e = gzs + 3.0
            edge_chunks: List[np.ndarray] = []

            m_l = (gxs == 0) | (~mask[gys, np.maximum(0, gxs - 1)])
            if np.any(m_l):
                x_e, y_e, z_e = wxs[m_l] - half, wys[m_l], gz_e[m_l]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e; seg[0::2, 1] = y_e - half; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e; seg[1::2, 1] = y_e + half; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_r = (gxs == w3e.grid_w - 1) | (~mask[gys, np.minimum(w3e.grid_w - 1, gxs + 1)])
            if np.any(m_r):
                x_e, y_e, z_e = wxs[m_r] + half, wys[m_r], gz_e[m_r]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e; seg[0::2, 1] = y_e - half; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e; seg[1::2, 1] = y_e + half; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_d = (gys == 0) | (~mask[np.maximum(0, gys - 1), gxs])
            if np.any(m_d):
                x_e, y_e, z_e = wxs[m_d], wys[m_d] - half, gz_e[m_d]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e - half; seg[0::2, 1] = y_e; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e + half; seg[1::2, 1] = y_e; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            m_u = (gys == w3e.grid_h - 1) | (~mask[np.minimum(w3e.grid_h - 1, gys + 1), gxs])
            if np.any(m_u):
                x_e, y_e, z_e = wxs[m_u], wys[m_u] + half, gz_e[m_u]
                seg = np.empty((len(x_e) * 2, 3), dtype=np.float32)
                seg[0::2, 0] = x_e - half; seg[0::2, 1] = y_e; seg[0::2, 2] = z_e
                seg[1::2, 0] = x_e + half; seg[1::2, 1] = y_e; seg[1::2, 2] = z_e
                edge_chunks.append(seg)

            if edge_chunks:
                e_verts = np.concatenate(edge_chunks, axis=0)
                GL.glLineWidth(2.2)
                GL.glColor4f(*edge_rgba)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, e_verts)
                GL.glDrawArrays(GL.GL_LINES, 0, len(e_verts))
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

        # 1. 已选地形选区（青蓝色高亮 + 外轮廓）
        if self._terrain_sel_verts:
            _draw_vert_mask(
                self._terrain_sel_verts,
                (0.22, 0.74, 0.97, 0.30),
                (0.38, 0.88, 1.0, 0.95),
                10.0,
            )

        # 2. 框选拖拽中的实时矩形框
        if self._terrain_sel_drag is not None:
            (g0x, g0y), (g1x, g1y) = self._terrain_sel_drag
            x0, x1 = min(g0x, g1x), max(g0x, g1x)
            y0, y1 = min(g0y, g1y), max(g0y, g1y)
            w0x, w0y = w3e.grid_to_world(x0, y0)
            w1x, w1y = w3e.grid_to_world(x1, y1)
            GL.glLineWidth(2.4)
            GL.glColor4f(0.38, 0.88, 1.0, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for wx, wy in ((w0x, w0y), (w1x, w0y), (w1x, w1y), (w0x, w1y)):
                gx_c, gy_c = w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx_c, gy_c) + 15.0)
            GL.glEnd()

        # 2b. 钢笔 / 自由套索实时绘制路径 + 起点闭合圆环
        if self._terrain_lasso_pts:
            pts_l = self._terrain_lasso_pts
            GL.glLineWidth(2.8)
            GL.glColor4f(0.98, 0.80, 0.18, 0.98)
            GL.glBegin(GL.GL_LINE_STRIP)
            for lgx, lgy in pts_l:
                wx, wy = w3e.grid_to_world(lgx, lgy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(lgx, lgy) + 16.0)
            GL.glEnd()

            # 从末点到当前鼠标的橡皮筋预览线，以及靠近起点时的闭合高亮
            close_snap = False
            if self._terrain_lasso_active and self._hover_grid is not None:
                hgx, hgy = self._hover_grid
                if 0.0 <= hgx <= w3e.grid_w - 1 and 0.0 <= hgy <= w3e.grid_h - 1:
                    if len(pts_l) >= 3 and math.hypot(hgx - pts_l[0][0], hgy - pts_l[0][1]) <= 1.25:
                        close_snap = True
                    lx, ly = pts_l[-1]
                    w0x, w0y = w3e.grid_to_world(lx, ly)
                    w1x, w1y = w3e.grid_to_world(pts_l[0][0], pts_l[0][1]) if close_snap else w3e.grid_to_world(hgx, hgy)
                    GL.glLineWidth(2.0)
                    GL.glColor4f(0.35, 1.0, 0.65, 0.92) if close_snap else GL.glColor4f(0.98, 0.92, 0.55, 0.72)
                    GL.glBegin(GL.GL_LINES)
                    GL.glVertex3f(w0x, w0y, self.sample_ground_z(lx, ly) + 16.0)
                    GL.glVertex3f(w1x, w1y, self.sample_ground_z(pts_l[0][0] if close_snap else hgx, pts_l[0][1] if close_snap else hgy) + 16.0)
                    GL.glEnd()

            # 起点（“头”）醒目圆环标记：靠近可闭合时变亮绿放大
            s_gx, s_gy = pts_l[0]
            swx, swy = w3e.grid_to_world(s_gx, s_gy)
            swz = self.sample_ground_z(s_gx, s_gy) + 18.0
            r_head = 76.0 if close_snap else 46.0
            GL.glLineWidth(3.0 if close_snap else 2.2)
            GL.glColor4f(0.20, 1.0, 0.55, 1.0) if close_snap else GL.glColor4f(1.0, 0.45, 0.25, 1.0)
            GL.glBegin(GL.GL_LINE_LOOP)
            for seg_i in range(20):
                ang = 2.0 * math.pi * seg_i / 20.0
                GL.glVertex3f(swx + math.cos(ang) * r_head, swy + math.sin(ang) * r_head, swz)
            GL.glEnd()

        # 3. 粘贴模式实时悬停预览（翠绿色贴地虚影 + 中心准星）
        if self._terrain_paste_active and self._terrain_paste_offsets and self._hover_grid is not None:
            hgx, hgy = self._hover_grid
            if 0.0 <= hgx <= w3e.grid_w - 1 and 0.0 <= hgy <= w3e.grid_h - 1:
                pw, ph = self._terrain_paste_size
                base_gx = int(round(hgx - (pw - 1) * 0.5))
                base_gy = int(round(hgy - (ph - 1) * 0.5))
                preview_set = {
                    (base_gx + dx, base_gy + dy)
                    for dx, dy in self._terrain_paste_offsets
                    if w3e.in_bounds(base_gx + dx, base_gy + dy)
                }
                _draw_vert_mask(
                    preview_set,
                    (0.16, 0.85, 0.52, 0.36),
                    (0.35, 1.0, 0.68, 0.98),
                    13.0,
                )
                # 中心十字准星
                cx_w, cy_w = w3e.grid_to_world(base_gx + (pw - 1) * 0.5, base_gy + (ph - 1) * 0.5)
                cz = self.sample_ground_z(hgx, hgy) + 18.0
                GL.glLineWidth(2.5)
                GL.glColor4f(0.98, 0.92, 0.25, 0.98)
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(cx_w - 96.0, cy_w, cz)
                GL.glVertex3f(cx_w + 96.0, cy_w, cz)
                GL.glVertex3f(cx_w, cy_w - 96.0, cz)
                GL.glVertex3f(cx_w, cy_w + 96.0, cz)
                GL.glEnd()

        GL.glDepthMask(GL.GL_TRUE)

    def _draw_brush_ring_gl(self) -> None:
        if self._w3e is None:
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_DEPTH_TEST)

        # 1. 排布/直线铺路/线性坡道 实时引导线与预览落点
        if self._placement_overlay_guide:
            GL.glLineWidth(2.6)
            GL.glColor4f(0.22, 0.88, 0.98, 0.94)
            GL.glBegin(GL.GL_LINE_LOOP if self._placement_overlay_closed else GL.GL_LINE_STRIP)
            for wx, wy in self._placement_overlay_guide:
                gx_p, gy_p = self._w3e.world_to_grid(wx, wy)
                GL.glVertex3f(wx, wy, self.sample_ground_z(gx_p, gy_p) + 14.0)
            GL.glEnd()
        if self._placement_overlay_points:
            GL.glLineWidth(2.0)
            GL.glColor4f(0.98, 0.84, 0.16, 0.95)
            for wx, wy in self._placement_overlay_points[:240]:
                gx_p, gy_p = self._w3e.world_to_grid(wx, wy)
                gz_p = self.sample_ground_z(gx_p, gy_p) + 14.0
                r_pt = 26.0
                GL.glBegin(GL.GL_LINE_LOOP)
                for s in range(12):
                    a = 2.0 * math.pi * s / 12
                    GL.glVertex3f(wx + math.cos(a) * r_pt, wy + math.sin(a) * r_pt, gz_p)
                GL.glEnd()

        show_ring = (
            self._tool in ("tex", "cliff", "height", "water", "flags", "pathing")
            or (self._tool == "place_doodad" and self._doodad_place_mode in ("brush", "erase"))
        )
        if not show_ring or self._hover_grid is None:
            GL.glEnable(GL.GL_DEPTH_TEST)
            return
        gx, gy = self._hover_grid
        if not (0.0 <= gx <= self._w3e.grid_w - 1 and 0.0 <= gy <= self._w3e.grid_h - 1):
            GL.glEnable(GL.GL_DEPTH_TEST)
            return

        GL.glLineWidth(2.2)
        if self._tool == "place_doodad":
            if self._doodad_place_mode == "erase":
                GL.glColor4f(0.96, 0.28, 0.28, 0.92)
            else:
                GL.glColor4f(0.20, 0.90, 0.52, 0.92)
            shape = "circle"
        else:
            col_map = {
                "water": (0.22, 0.74, 0.97, 0.88),
                "flags": (0.75, 0.52, 0.99, 0.88),
                "cliff": (0.98, 0.57, 0.24, 0.88),
                "pathing": (0.98, 0.30, 0.55, 0.92),
            }
            GL.glColor4f(*col_map.get(self._tool, (0.13, 0.85, 0.42, 0.88)))
            shape = self._brush_shape

        rad = max(0.22, float(self._brush_radius) * 0.25) if self._tool == "pathing" else max(0.65, float(self._brush_radius) - 0.35)

        if shape == "square":
            GL.glBegin(GL.GL_LINE_LOOP)
            corners = [(gx - rad, gy - rad), (gx + rad, gy - rad), (gx + rad, gy + rad), (gx - rad, gy + rad)]
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(8):
                    t = s / 8.0
                    px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        elif shape == "diamond":
            GL.glBegin(GL.GL_LINE_LOOP)
            corners = [(gx, gy - rad), (gx + rad, gy), (gx, gy + rad), (gx - rad, gy)]
            for ci in range(4):
                x0, y0 = corners[ci]
                x1, y1 = corners[(ci + 1) % 4]
                for s in range(8):
                    t = s / 8.0
                    px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        elif shape == "spray":
            segs = 48
            GL.glBegin(GL.GL_LINES)
            for s in range(0, segs, 2):
                a0 = 2.0 * math.pi * s / segs
                a1 = 2.0 * math.pi * (s + 1) / segs
                for a in (a0, a1):
                    px, py = gx + math.cos(a) * rad, gy + math.sin(a) * rad
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
        else:
            segs = 48
            GL.glBegin(GL.GL_LINE_LOOP)
            for s in range(segs):
                a = 2.0 * math.pi * s / segs
                px, py = gx + math.cos(a) * rad, gy + math.sin(a) * rad
                wx, wy = self._w3e.grid_to_world(px, py)
                GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
            GL.glEnd()
            if shape == "soft":
                # 柔边衰减双圈提示（内圈 55% 核心区）
                r_in = rad * 0.55
                GL.glLineWidth(1.4)
                GL.glBegin(GL.GL_LINE_LOOP)
                for s in range(36):
                    a = 2.0 * math.pi * s / 36
                    px, py = gx + math.cos(a) * r_in, gy + math.sin(a) * r_in
                    wx, wy = self._w3e.grid_to_world(px, py)
                    GL.glVertex3f(wx, wy, self.sample_ground_z(px, py) + 10.0)
                GL.glEnd()
        GL.glEnable(GL.GL_DEPTH_TEST)


    def hit_test_unit(self, sx: float, sy: float) -> int:
        if self._w3e is None:
            return -1
        best_idx = -1
        best_key = (float("inf"), float("inf"))
        for idx, u in enumerate(self._units):
            gx, gy = self._w3e.world_to_grid(u.x, u.y)
            gz = self.sample_ground_z(gx, gy)
            proj = self.project_world(u.x, u.y, gz + 35.0)
            if proj is None:
                continue
            ux, uy, depth = proj
            d = math.hypot(sx - ux, sy - uy)
            if d < 28.0:
                key = (depth, d)
                if key < best_key:
                    best_key = key
                    best_idx = idx
        return best_idx

    def hit_test_doodad(self, sx: float, sy: float) -> int:
        if self._w3e is None or not self._doodads:
            return -1
        xyz = self._ensure_doodad_xyz()
        if len(xyz) == 0:
            return -1
        pts = xyz.copy()
        pts[:, 2] += 38.0
        px, py, cz = self._project_world_batch(pts)
        dx = px - np.float32(sx)
        dy = py - np.float32(sy)
        dist2 = dx * dx + dy * dy
        cand = np.flatnonzero((cz > 25.0) & (dist2 < 900.0))
        if len(cand) == 0:
            return -1
        best_idx = -1
        best_key = (float("inf"), float("inf"))
        hidden = self._hidden_scene_keys
        for ci in cand:
            idx = int(ci)
            if hidden:
                dd = self._doodads[idx]
                if f"doodad:{dd.creation_id if dd.creation_id > 0 else idx + 1}" in hidden:
                    continue
            key = (float(cz[idx]), float(dist2[idx]))
            if key < best_key:
                best_key = key
                best_idx = idx
        return best_idx

    def mousePressEvent(self, e) -> None:
        if self._w3e is None:
            return
        pos = e.position()
        if e.button() == Qt.MouseButton.LeftButton:
            if not self._minimap_rect.isEmpty() and self._minimap_rect.contains(pos):
                self._dragging_minimap = True
                self._jump_minimap(pos)
                return
            self._drag_mode = "left"
            gx, gy = self.screen_to_grid(pos.x(), pos.y())
            self._hover_grid = (gx, gy)
            if bool(e.modifiers() & Qt.KeyboardModifier.AltModifier):
                # Alt+左键 吸管工具：吸取点击处的单位/装饰物/地表纹理/悬崖层高
                uhit = self.hit_test_unit(pos.x(), pos.y())
                dhit = -1 if uhit >= 0 else self.hit_test_doodad(pos.x(), pos.y())
                self._drag_mode = ""
                self.sig_eyedropper.emit(gx, gy, uhit, dhit)
                self.update()
                return
            if self._tool == "select_unit":
                uhit = self.hit_test_unit(pos.x(), pos.y())
                if uhit >= 0:
                    self.sig_select_hit.emit(uhit)
                else:
                    dhit = self.hit_test_doodad(pos.x(), pos.y())
                    if dhit >= 0:
                        self.sig_select_doodad.emit(dhit)
                    else:
                        # 空地拖动：启动 WE 框选多选选框
                        self._drag_mode = "box_select"
                        self._box_select_start = pos
                        self._box_select_cur = pos
                        self.sig_select_hit.emit(-1)
                        self.update()
                        return
            self.sig_left_down.emit(gx, gy)
            self.update()
        elif e.button() in (Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton):
            ctrl = bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier)
            self._drag_mode = "orbit" if ctrl else "pan"
            self._last_mouse = pos

    def mouseMoveEvent(self, e) -> None:
        if self._w3e is None:
            return
        pos = e.position()
        if self._dragging_minimap:
            self._jump_minimap(pos)
            return
        if self._drag_mode in ("pan", "orbit") and self._last_mouse is not None:
            dx = pos.x() - self._last_mouse.x()
            dy = pos.y() - self._last_mouse.y()
            self._last_mouse = pos
            if self._drag_mode == "orbit" or bool(e.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.cam.orbit_delta(dx, dy)
            else:
                self.cam.pan_screen_delta(dx, dy, max(1, self.width()), max(1, self.height()))
            self.update()
            return

        if self._drag_mode == "box_select":
            self._box_select_cur = pos
            self.update()
            return

        if not self._minimap_rect.isEmpty() and self._minimap_rect.contains(pos):
            if self._hover_grid is not None:
                self._hover_grid = None
                if self._needs_hover_gl_repaint():
                    self.update()
            return

        now_t = time.perf_counter()
        if self._drag_mode == "left":
            gx, gy = self.screen_to_grid(pos.x(), pos.y())
            self._hover_grid = (gx, gy)
            self.sig_left_drag.emit(gx, gy)
            if now_t - self._last_hover_emit_t >= 0.04:
                self._last_hover_emit_t = now_t
                self.sig_hover.emit(gx, gy)
            self.update()
            return

        # 非拖拽纯悬停：节流射线检测与状态栏刷新，并在选择/区域模式下跳过无意义的 3D 全量重绘
        if now_t - self._last_hover_ray_t < 0.025:
            return
        self._last_hover_ray_t = now_t
        gx, gy = self.screen_to_grid(pos.x(), pos.y())
        self._hover_grid = (gx, gy)
        if now_t - self._last_hover_emit_t >= 0.045:
            self._last_hover_emit_t = now_t
            self.sig_hover.emit(gx, gy)
        if self._needs_hover_gl_repaint():
            self.update()

    def _needs_hover_gl_repaint(self) -> bool:
        """当前工具在纯鼠标悬停时是否需要在 3D 视口内重绘笔刷圈/虚影/粘贴预览。"""
        if self._tool in ("tex", "cliff", "height", "water", "flags", "pathing", "place_unit", "place_doodad"):
            return True
        if self._tool == "terrain_copy" and (self._terrain_paste_active or self._terrain_lasso_active):
            return True
        return False

    def mouseReleaseEvent(self, e) -> None:
        if self._dragging_minimap:
            self._dragging_minimap = False
            return
        if self._drag_mode == "box_select":
            self._drag_mode = ""
            if self._box_select_start is not None and self._box_select_cur is not None and self._w3e is not None:
                x0, y0 = self._box_select_start.x(), self._box_select_start.y()
                x1, y1 = self._box_select_cur.x(), self._box_select_cur.y()
                rx0, rx1 = min(x0, x1), max(x0, x1)
                ry0, ry1 = min(y0, y1), max(y0, y1)
                if (rx1 - rx0) >= 6.0 or (ry1 - ry0) >= 6.0:
                    u_hits: List[int] = []
                    d_hits: List[int] = []
                    for idx, u in enumerate(self._units):
                        if f"unit:{u.creation_id if u.creation_id > 0 else idx + 1}" in self._hidden_scene_keys:
                            continue
                        gx, gy = self._w3e.world_to_grid(u.x, u.y)
                        proj = self.project_world(u.x, u.y, self.sample_ground_z(gx, gy) + 35.0)
                        if proj and rx0 <= proj[0] <= rx1 and ry0 <= proj[1] <= ry1:
                            u_hits.append(idx)
                    if self._doodads:
                        xyz = self._ensure_doodad_xyz()
                        if len(xyz) > 0:
                            pts = xyz.copy()
                            pts[:, 2] += 38.0
                            px, py, cz = self._project_world_batch(pts)
                            hit_arr = np.flatnonzero((cz > 25.0) & (px >= rx0) & (px <= rx1) & (py >= ry0) & (py <= ry1))
                            hidden = self._hidden_scene_keys
                            for ci in hit_arr:
                                idx = int(ci)
                                if hidden:
                                    d = self._doodads[idx]
                                    if f"doodad:{d.creation_id if d.creation_id > 0 else idx + 1}" in hidden:
                                        continue
                                d_hits.append(idx)
                    self.sig_box_select.emit(u_hits, d_hits)
            self._box_select_start = None
            self._box_select_cur = None
            self.update()
            return
        if self._drag_mode == "left":
            self._drag_mode = ""
            self.sig_left_up.emit()
        elif self._drag_mode in ("pan", "orbit"):
            self._drag_mode = ""
            self._last_mouse = None

    def leaveEvent(self, _e) -> None:
        self._hover_grid = None
        self.update()

    def wheelEvent(self, e: QWheelEvent) -> None:
        if self._w3e is None:
            return
        delta = e.angleDelta().y()
        if delta == 0:
            return
        step = 1 if delta > 0 else -1
        mods = e.modifiers()
        if mods & Qt.KeyboardModifier.AltModifier:
            self.sig_wheel_modifier.emit("alt", step)
        elif mods & Qt.KeyboardModifier.ShiftModifier:
            self.sig_wheel_modifier.emit("shift", step)
        elif mods & Qt.KeyboardModifier.ControlModifier:
            self.sig_wheel_modifier.emit("ctrl", step)
        else:
            self.cam.zoom_step(step)
            self.update()
