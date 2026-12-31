"""3D 视口 2D HUD 状态栏、9 档通行图例与可点击小地图叠加层 Mixin。"""

from __future__ import annotations

import math

from OpenGL import GL
from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap

from ..terrain_editor.store import OWNER_COLOR_MAP

_HUD_FONT_9B = QFont("Consolas", 9, QFont.Weight.Bold)
_HUD_FONT_8B = QFont("Consolas", 8, QFont.Weight.Bold)
_HUD_FONT_10B = QFont("Consolas", 10, QFont.Weight.Bold)


class TerrainGLHudMixin:
    """封装 TerrainGLWidget 的 2D HUD、图例与小地图绘制及点击跳转。"""

    def _paint_hud_overlay(self) -> None:
        if getattr(self, "_w3e", None) is None:
            return
        try:
            p = QPainter(self)
        except (AttributeError, RuntimeError):
            return
        if not p.isActive():
            return
        try:
            self._paint_hud_overlay_body(p)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            pass
        finally:
            try:
                if p.isActive():
                    p.end()
            except (AttributeError, RuntimeError):
                pass

    def _paint_hud_overlay_body(self, p: QPainter) -> None:
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 左上角 WE GPU 状态角标
        p.setFont(_HUD_FONT_9B)
        grid_tag = f"  |  网格 {self._grid_level or '关'}"
        snap_tag = f"  吸附 {self._snap_units or '关'}"
        pm_names = {
            "basic": "标准通行",
            "buildable": "7类可建",
            "wpm_fine": "32微格WPM",
            "walk_only": "地面行走",
            "fly_only": "空中飞行",
            "water_nav": "水域两栖",
            "slope_heat": "坡度高地",
            "blight_bound": "荒芜边界",
        }
        path_tag = f"  {pm_names.get(self._pathing_mode, '通行图')}(P)" if self._pathing_mode != "off" else "  通行 关"
        look = self.get_diablo4_lookdev_state() if hasattr(self, "get_diablo4_lookdev_state") else {}
        look_name = str(look.get("preset", "vanilla_2002"))
        try:
            status = self.get_realtime_render_status() if hasattr(self, "get_realtime_render_status") else None
        except (AttributeError, RuntimeError):
            status = None
        state = status if isinstance(status, dict) and status else look
        scene = state.get("scene_name") or state.get("volume_name")
        source = f"场景 {scene}" if scene else f"LOOKDEV {look_name}"
        try:
            look_tier_value = float(look.get("hardware_tier", 2))
            look_tier = int(look_tier_value) if math.isfinite(look_tier_value) else 2
        except (TypeError, ValueError, OverflowError):
            look_tier = 2
        available = max(0, self.width() - (148 if self._pathing_mode != "off" else 28))

        def draw_row(text, font, y, height, color):
            p.setFont(font)
            metrics = p.fontMetrics()
            text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, available)
            p.fillRect(8, y, metrics.horizontalAdvance(text) + 12, height, QColor(11, 15, 25, 195))
            p.setPen(QColor(color))
            p.drawText(14, y, available, height, Qt.AlignmentFlag.AlignVCenter, text)

        camera = f"WE 3D GPU  |  偏航 {self.cam.yaw_deg:.0f}°  俯角 {self.cam.pitch_deg:.0f}°  距 {self.cam.distance:.0f}"
        draw_row(f"{camera}{grid_tag}{snap_tag}{path_tag}  |  {source}", _HUD_FONT_9B, 8, 22, "#E2E8F0")

        fps = 0.0
        frame_ms = float(getattr(self, "_last_paint_ms", 0.0) or 0.0)
        if frame_ms > 0.001:
            fps = 1000.0 / frame_ms
        tri = max(0, int(getattr(self, "_frame_triangle_count", 0) or 0))
        mapper = {"agx": "AgX", "aces": "ACES"}.get(str(state.get("tone_mapper")).lower())
        features = []
        if state.get("hdr_post", True):
            if mapper:
                features.append(mapper)
            if state.get("bloom"):
                features.append("Bloom")
        for key, label in (("shadow_map", "Shadow"), ("pom", "POM"), ("mdx_lit", "MDX-PBR")):
            if state.get(key):
                features.append(label)
        if state is look and not features:
            preview = look.get("preview_mode") or look.get("biome_label")
            if preview and preview not in (scene, look_name):
                features.append(str(preview))
        stats = f"HW T{max(0, min(4, look_tier))}  |  TRI {tri:,}  |  FPS {fps:.1f}"
        draw_row("  |  ".join([stats, *features]), _HUD_FONT_8B, 32, 20, "#BAE6FD")

        compare = self.get_diablo4_split_compare_state() if hasattr(self, "get_diablo4_split_compare_state") else {}
        if state.get("split_compare", compare.get("enabled")) and self.width() > 260 and self.height() > 100:
            slider_y = self.height() - 24
            sx = 16
            reserve = self._minimap_size + 12 if self.width() >= 280 and self.height() >= 220 else 0
            sw = self.width() - 2 * sx - reserve
            if sw < 120:
                sx = 6
                sw = self.width() - 2 * sx - reserve
            try:
                split_value = float(state.get("split_position", compare.get("position", 0.5)))
                if not math.isfinite(split_value):
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                split_value = 0.5
            split_x = sx + int(sw * max(0.02, min(0.98, split_value)))
            p.fillRect(sx, slider_y - 4, sw, 8, QColor(15, 23, 42, 220))
            p.setPen(QPen(QColor("#38BDF8"), 1.4))
            p.drawLine(sx, slider_y, sx + sw, slider_y)
            p.setPen(QPen(QColor("#F8FAFC"), 2.0))
            p.drawLine(split_x, slider_y - 9, split_x, slider_y + 9)
            p.setFont(_HUD_FONT_8B)
            p.setPen(QColor("#CBD5E1"))
            right = "2026 " + (mapper or "AgX") if state.get("hdr_post", True) else "2026"
            p.fillRect(sx, slider_y - 29, sw, 18, QColor(11, 15, 25, 200))
            p.drawText(sx + 2, slider_y - 15, "2002")
            p.drawText(sx + sw - p.fontMetrics().horizontalAdvance(right) - 2, slider_y - 15, right)

        # 通行图例角标（右上角，仅开启通行图时显示；完整对齐 9 档魔兽原生通行与地形分析）
        if self._pathing_mode != "off":
            if self._pathing_mode == "buildable":
                items = [
                    ("#4ADE80", "可建平地 00"),
                    ("#F59E0B", "陡坡不可建"),
                    ("#FACC15", "仅禁建 08"),
                    ("#38BDF8", "仅禁飞 04"),
                    ("#FB923C", "仅禁走 02"),
                    ("#EF4444", "禁走建 0A"),
                    ("#EC4899", "全阻挡 0E"),
                ]
            elif self._pathing_mode == "wpm_fine":
                items = [
                    ("#EC4899", "全阻挡 0E"),
                    ("#EF4444", "禁走建 0A"),
                    ("#FB923C", "仅禁走 02"),
                    ("#38BDF8", "仅禁飞 04"),
                    ("#FACC15", "仅禁建 08"),
                    ("#4ADE80", "强通 00"),
                    ("#22D3EE", "可走斜坡"),
                ]
            elif self._pathing_mode == "walk_only":
                items = [
                    ("#4ADE80", "陆地可行走"),
                    ("#38BDF8", "浅水涉水区"),
                    ("#22D3EE", "斜坡打通口"),
                    ("#EF4444", "禁走/悬崖/深水"),
                ]
            elif self._pathing_mode == "fly_only":
                items = [
                    ("#34D399", "全图可飞行"),
                    ("#38BDF8", "禁飞空气墙 04"),
                    ("#F43F5E", "地图边界 80"),
                ]
            elif self._pathing_mode == "water_nav":
                items = [
                    ("#2563EB", "深水(船只/禁走)"),
                    ("#22D3EE", "浅水(涉水/两栖)"),
                    ("#84CC16", "陆地通行区"),
                    ("#EF4444", "悬崖/边界"),
                ]
            elif self._pathing_mode == "slope_heat":
                items = [
                    ("#38BDF8", "低地层 (L1)"),
                    ("#4ADE80", "中地层 (L2-3)"),
                    ("#FACC15", "高地层 (L4+)"),
                    ("#FB923C", "陡坡预警"),
                    ("#EF4444", "悬崖断层"),
                    ("#22D3EE", "可走斜坡"),
                ]
            elif self._pathing_mode == "blight_bound":
                items = [
                    ("#A855F7", "荒芜之地 40"),
                    ("#F43F5E", "黑幕边界 80"),
                    ("#22D3EE", "斜坡标记 10"),
                ]
            else:
                items = [
                    ("#EF4444", "不可通行"),
                    ("#C084FC", "浅水/不可建"),
                    ("#22D3EE", "可走斜坡"),
                ]
            lw = 112
            lh = len(items) * 17 + 10
            lx = self.width() - lw - 10
            ly = 8
            p.fillRect(lx, ly, lw, lh, QColor(11, 15, 25, 200))
            p.setPen(QPen(QColor("#475569"), 1.0))
            p.drawRect(lx, ly, lw, lh)
            p.setFont(_HUD_FONT_8B)
            for ii, (chex, clbl) in enumerate(items):
                iy = ly + 7 + ii * 17
                p.fillRect(lx + 8, iy, 10, 10, QColor(chex))
                p.setPen(QColor("#E2E8F0"))
                p.drawText(lx + 24, iy + 9, clbl)

        # 单位与区域名称标签（裁剪屏外标签，避免千怪场景无效绘制）
        p.setFont(_HUD_FONT_8B)
        cw_hud, ch_hud = self.width(), self.height()
        for idx, u in enumerate(self._units):
            gx, gy = self._w3e.world_to_grid(u.x, u.y)
            gz = self.sample_ground_z(gx, gy)
            proj = self.project_world(u.x, u.y, gz + 95.0)
            if proj is None:
                continue
            sx, sy, depth = proj
            if sx < -120.0 or sx > cw_hud + 120.0 or sy < -32.0 or sy > ch_hud + 32.0:
                continue
            is_sel = idx == self._selected_unit_idx
            if depth < 2600.0 or is_sel or u.type_id == "sloc":
                txt = f"★ P{u.player + 1} 出生点" if u.type_id == "sloc" else self._unit_name_map.get(u.type_id, u.type_id)
                p.setPen(QColor("#FDE047") if (is_sel or u.type_id == "sloc") else QColor("#F8FAFC"))
                p.drawText(int(sx) - len(txt) * 4, int(sy), txt)

        for idx, r in enumerate(self._regions):
            mx, my = (r.left + r.right) * 0.5, (r.bottom + r.top) * 0.5
            gx, gy = self._w3e.world_to_grid(mx, my)
            proj = self.project_world(mx, my, self.sample_ground_z(gx, gy) + 20.0)
            if proj is not None:
                p.setPen(QColor("#FACC15") if idx == self._selected_region_idx else QColor(*r.color_rgb))
                p.drawText(int(proj[0]) - len(r.name) * 4, int(proj[1]), f"📐 {r.name}")

        # 右下角交互小地图
        cw, ch = self.width(), self.height()
        sz = self._minimap_size
        if cw >= 280 and ch >= 220:
            x0, y0 = cw - sz - 12, ch - sz - 12
            self._minimap_rect = QRectF(x0, y0, sz, sz)
            if self._minimap_dirty or self._minimap_pm is None:
                import io
                im = Image.open(io.BytesIO(self._w3e.to_ppm_bytes())).convert("RGB").resize((sz, sz), Image.Resampling.BILINEAR)
                raw = im.tobytes("raw", "RGB")
                qimg = QImage(raw, sz, sz, sz * 3, QImage.Format.Format_RGB888).copy()
                self._minimap_pm = QPixmap.fromImage(qimg)
                self._minimap_dirty = False

            p.fillRect(x0 - 3, y0 - 3, sz + 6, sz + 6, QColor(11, 15, 25, 220))
            p.setPen(QPen(QColor("#64748B"), 1.5))
            p.drawRect(x0 - 3, y0 - 3, sz + 6, sz + 6)
            if self._minimap_pm is not None:
                p.drawPixmap(x0, y0, self._minimap_pm)

            gw = max(1, self._w3e.grid_w - 1)
            gh = max(1, self._w3e.grid_h - 1)
            for u in self._units:
                gx, gy = self._w3e.world_to_grid(u.x, u.y)
                mx = x0 + max(0.0, min(1.0, gx / gw)) * sz
                my = y0 + max(0.0, min(1.0, 1.0 - gy / gh)) * sz
                col = "#FACC15" if u.type_id == "sloc" else OWNER_COLOR_MAP.get(u.player, "#F59E0B")
                p.fillRect(int(mx) - 2, int(my) - 2, 4, 4, QColor(col))

            cgx, cgy = self._w3e.world_to_grid(self.cam.target_x, self.cam.target_y)
            tx = x0 + max(0.0, min(1.0, cgx / gw)) * sz
            ty = y0 + max(0.0, min(1.0, 1.0 - cgy / gh)) * sz
            p.setPen(QPen(QColor("#FDE047"), 1.5))
            p.drawRect(int(tx) - 9, int(ty) - 7, 18, 14)
        else:
            self._minimap_rect = QRectF()

        # 排布 / 直线铺路 / 线性坡道 顶部居中状态提示条
        if self._placement_overlay_label:
            p.setFont(_HUD_FONT_10B)
            lbl_txt = self._placement_overlay_label
            bw = min(available, max(140, p.fontMetrics().horizontalAdvance(lbl_txt) + 28))
            lbl_txt = p.fontMetrics().elidedText(lbl_txt, Qt.TextElideMode.ElideRight, max(0, bw - 12))
            bx = 14 + (available - bw) // 2
            p.fillRect(bx, 60, bw, 28, QColor(15, 23, 42, 215))
            p.setPen(QPen(QColor("#38BDF8"), 1.4))
            p.drawRect(bx, 60, bw, 28)
            p.setPen(QColor("#FDE047"))
            p.drawText(bx, 60, bw, 28, Qt.AlignmentFlag.AlignCenter, lbl_txt)

        # 框选多选绿色半透明选框（WE 风格）
        if self._box_select_start is not None and self._box_select_cur is not None:
            x0, y0 = self._box_select_start.x(), self._box_select_start.y()
            x1, y1 = self._box_select_cur.x(), self._box_select_cur.y()
            rx, ry = min(x0, x1), min(y0, y1)
            rw, rh = abs(x1 - x0), abs(y1 - y0)
            p.fillRect(int(rx), int(ry), int(rw), int(rh), QColor(34, 197, 94, 48))
            p.setPen(QPen(QColor("#22C55E"), 1.6))
            p.drawRect(int(rx), int(ry), int(rw), int(rh))

    # ── 鼠标交互（左键绘制/选单位、右键平移、Ctrl+右键旋转、滚轮缩放、小地图导航）─
    def _jump_minimap(self, pos: QPointF) -> None:
        if self._w3e is None or self._minimap_rect.isEmpty():
            return
        u = max(0.0, min(1.0, (pos.x() - self._minimap_rect.left()) / self._minimap_rect.width()))
        v = max(0.0, min(1.0, (pos.y() - self._minimap_rect.top()) / self._minimap_rect.height()))
        gx = u * (self._w3e.grid_w - 1)
        gy = (1.0 - v) * (self._w3e.grid_h - 1)
        wx, wy = self._w3e.grid_to_world(gx, gy)
        self.cam.target_x = wx
        self.cam.target_y = wy
        self.cam.target_z = self.sample_ground_z(gx, gy)
        self.update()

