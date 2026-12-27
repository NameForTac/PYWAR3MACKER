"""地形编辑器：地表纹理、悬崖类型槽位与图块集主题管理 Mixin。"""

from __future__ import annotations

import shutil
from pathlib import Path, PureWindowsPath
from typing import Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from ..terrain_editor.store import tile_label_and_rgb
from .terrain_dialogs import (
    AddTileSlotDialog as _AddTileSlotDialog,
    CLIFF_QUICK_PRESETS as _CLIFF_QUICK_PRESETS,
    FULL_TILESET_THEMES as _FULL_TILESET_THEMES,
    GROUND_QUICK_PRESETS as _GROUND_QUICK_PRESETS,
    TexturePresetDialog as _TexturePresetDialog,
)
from .terrain_gl import _TILE_CODE_TO_BLP


class TerrainTextureOpsMixin:
    """封装地表/悬崖槽位增删、纹理替换、主题一键套用与悬崖边缘去草逻辑。"""

    @staticmethod
    def _safe_rel_path(rel_path: str) -> Optional[Path]:
        """Return a normalized relative resource path, rejecting traversal and roots."""
        if not isinstance(rel_path, str):
            return None
        normalized = rel_path.replace("\\", "/").strip()
        if not normalized:
            return None
        rel = Path(normalized)
        windows_rel = PureWindowsPath(normalized)
        if (
            rel.is_absolute()
            or rel.drive
            or windows_rel.drive
            or windows_rel.root
            or any(part in ("", "..") for part in rel.parts)
        ):
            return None
        return rel

    @classmethod
    def _safe_destination(cls, base: Path, rel_path: str) -> Optional[Path]:
        rel = cls._safe_rel_path(rel_path)
        if rel is None:
            return None
        try:
            base_resolved = base.resolve()
            destination = (base / rel).resolve()
            destination.relative_to(base_resolved)
        except (OSError, RuntimeError, ValueError):
            return None
        return destination

    def _invalidate_texture_caches(self) -> None:
        loader = getattr(self, "_asset_loader", None)
        if loader is None:
            return
        invalidate = getattr(loader, "invalidate_resource_caches", None)
        if callable(invalidate):
            invalidate()

    @staticmethod
    def _normalise_local_texture(image, is_cliff: bool):
        """Keep replacement images in the dimensions expected by the Warcraft atlas."""
        from PIL import Image

        work = image.convert("RGBA")
        width, height = work.size
        if is_cliff:
            if width != height or width < 32:
                raise ValueError("悬崖贴图必须是至少 32×32 的正方形")
            return work
        if width >= 256 and height >= 256 and height % 4 == 0 and (width == height or width == height * 2):
            return work
        if width == height and 32 <= width < 256 and 256 % width == 0:
            atlas = Image.new(work.mode, (256, 256))
            for y in range(0, 256, height):
                for x in range(0, 256, width):
                    atlas.paste(work, (x, y))
            return atlas
        raise ValueError("地表贴图必须是 4×4/8×4 图集，或可平铺为 256×256 图集的正方形")

    @classmethod
    def _encode_local_texture(cls, path: Path, is_cliff: bool) -> bytes:
        from PIL import Image
        from ..terrain_editor.mdx_renderer import encode_blp1

        with Image.open(path) as image:
            return encode_blp1(cls._normalise_local_texture(image, is_cliff))

    def _resolve_tile_blp_rel(self, code: str) -> Optional[str]:
        """解析地表代码对应的魔兽3 原版 BLP 路径（优先完整 TerrainArt\\Terrain.slk，回退内置表）。"""
        slk = self._asset_loader.get_terrain_slk() if self._asset_loader is not None else {}
        return slk.get(code) or _TILE_CODE_TO_BLP.get(code)

    def _is_tile_replaced(self, code: str) -> bool:
        if code in self.gl_view._custom_tex_overrides:
            return True
        blp_rel = self._resolve_tile_blp_rel(code)
        if not blp_rel:
            return False
        cfg = self.get_cfg()
        for base in (
            cfg.project_path / "assets" if cfg.project_dir else None,
            cfg.map_lni_dir / "resource" if cfg.map_name else None,
            cfg.map_lni_dir / "map" if cfg.map_name else None,
        ):
            if base is not None:
                destination = self._safe_destination(base, blp_rel)
                if destination is not None and destination.is_file():
                    return True
        return False

    @staticmethod
    def _update_imp_ini(lni_dir: Path, rel_path: str, remove: bool = False) -> None:
        """在 dist/maps/<图名>/table/imp.ini 中登记或移除指定资源相对路径（反斜杠格式）。"""
        imp_ini = lni_dir / "table" / "imp.ini"
        if not lni_dir.is_dir():
            return
        imp_ini.parent.mkdir(parents=True, exist_ok=True)
        rel = TerrainTextureOpsMixin._safe_rel_path(rel_path)
        if rel is None:
            return
        norm = rel.as_posix().replace("/", "\\")
        entries: List[str] = []
        if imp_ini.is_file():
            for ln in imp_ini.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = ln.strip()
                if s.startswith('"') and (s.endswith('",') or s.endswith('"')):
                    raw = s.rstrip(",").strip('"').replace("\\\\", "\\").replace('\\"', '"')
                    if raw:
                        entries.append(raw)
        low_target = norm.lower()
        if remove:
            entries = [e for e in entries if e.replace("/", "\\").lower() != low_target]
        else:
            if not any(e.replace("/", "\\").lower() == low_target for e in entries):
                entries.append(norm)
        lines = ["import = {"]
        for item in entries:
            escaped = item.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'"{escaped}",')
        lines.append("}")
        imp_ini.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def _make_tile_icon(self, code: str, fallback_rgb: Tuple[int, int, int]) -> QIcon:
        from PIL import Image
        from ..terrain_editor.mdx_renderer import decode_blp1
        img_rgb = None
        ov = self.gl_view._custom_tex_overrides.get(code)
        if ov and Path(ov).is_file():
            try:
                raw = Path(ov).read_bytes()
                im = decode_blp1(raw) if raw[:4] == b"BLP1" else Image.open(ov)
                if im is not None:
                    ic = im.convert("RGB")
                    w, h = ic.size
                    if raw[:4] == b"BLP1" and w >= 256 and h >= 256 and (w == h or w == h * 2):
                        tpx = h // 4
                        img_rgb = ic.crop((0, 0, tpx, tpx))
                    else:
                        img_rgb = ic
            except Exception:
                img_rgb = None
        if img_rgb is None:
            blp_path = self._resolve_tile_blp_rel(code)
            if blp_path:
                im = self._asset_loader.load_blp(blp_path)
                if im is not None:
                    ic = im.convert("RGB")
                    w, h = ic.size
                    if w >= 256 and h >= 256 and (w == h or w == h * 2):
                        tpx = h // 4
                        img_rgb = ic.crop((0, 0, tpx, tpx))
                    else:
                        img_rgb = ic
        if img_rgb is not None:
            sm = img_rgb.resize((24, 24), Image.Resampling.BILINEAR)
            qimg = QImage(sm.tobytes("raw", "RGB"), 24, 24, 24 * 3, QImage.Format.Format_RGB888).copy()
            return QIcon(QPixmap.fromImage(qimg))
        pm = QPixmap(24, 24)
        pm.fill(QColor(*fallback_rgb))
        return QIcon(pm)

    def _tile_display_label(self, code: str, idx: int = 0) -> Tuple[str, Tuple[int, int, int]]:
        """优先显示原版官方中文名（含图块集），无 MPQ 时回退内置表。"""
        lbl, rgb = tile_label_and_rgb(code, idx)
        if lbl.startswith("纹理 ") and self._asset_loader is not None:
            for item in self._asset_loader.get_terrain_tile_catalog():
                if item["id"] == code:
                    return (f"{item['name']} ({code})", rgb)
        return (lbl, rgb)

    def _on_add_tile_slot(self) -> None:
        if self._w3e is None:
            return
        if len(self._w3e.ground_tiles) >= 16:
            QMessageBox.information(self, "已达上限", "魔兽3 单张地图最多支持 16 个地表纹理槽。")
            return
        existing = set(self._w3e.ground_tiles)
        catalog = self._asset_loader.get_terrain_tile_catalog() if self._asset_loader is not None else []
        candidates = [it for it in catalog if it["id"] not in existing]
        if not candidates:
            # 无客户端 MPQ 时的离线兜底
            for c in _TILE_CODE_TO_BLP.keys():
                if not c.startswith("__") and c not in existing:
                    lbl, _ = tile_label_and_rgb(c, 0)
                    candidates.append(
                        {"id": c, "name": lbl.split(" (")[0], "tileset_char": c[:1].upper(), "tileset_dir": "", "tileset_cn": "常用地表", "blp": _TILE_CODE_TO_BLP[c]}
                    )
        if not candidates:
            QMessageBox.information(self, "提示", "所有原版地表纹理槽均已添加。")
            return
        ts_raw = self._w3e.tileset
        cur_ts = (ts_raw.decode("ascii", errors="ignore") if isinstance(ts_raw, (bytes, bytearray)) else str(ts_raw or "L"))[:1].upper()
        dlg = _AddTileSlotDialog(
            self,
            candidates=candidates,
            current_tileset=cur_ts,
            icon_builder=lambda code: self._make_tile_icon(code, tile_label_and_rgb(code, 0)[1]),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.picked_code:
            return
        code = dlg.picked_code
        self._push_undo()
        self._w3e.ground_tiles.append(code)
        self._w3e.custom_tileset = 1
        self._tex_idx = len(self._w3e.ground_tiles) - 1
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.invalidate_terrain_textures()
        self._schedule_autosync()
        lbl, _ = self._tile_display_label(code, self._tex_idx)
        self.on_log("OK", f"已为地图新增地表纹理槽 [{lbl}]（当前共 {len(self._w3e.ground_tiles)}/16 槽）。")

    def _on_remove_tile_slot(self) -> None:
        if self._w3e is None or not (0 <= self._tex_idx < len(self._w3e.ground_tiles)):
            return
        if len(self._w3e.ground_tiles) <= 1:
            QMessageBox.information(self, "无法移除", "地图至少需要保留 1 个地表纹理槽。")
            return
        del_idx = self._tex_idx
        code = self._w3e.ground_tiles[del_idx]
        self._push_undo()
        self._w3e.ground_tiles.pop(del_idx)
        ft = self._w3e.flags_and_texs
        max_idx = len(self._w3e.ground_tiles) - 1
        fallback_idx = min(max_idx, max(0, del_idx - 1))
        for i in range(len(ft)):
            b = ft[i]
            t = b & 0x0F
            if t == del_idx:
                nt = fallback_idx
            elif t > del_idx:
                nt = min(max_idx, t - 1)
            else:
                nt = min(max_idx, t)
            if nt != t:
                ft[i] = (b & 0xF0) | nt
        self._w3e.custom_tileset = 1
        self._tex_idx = min(self._tex_idx, len(self._w3e.ground_tiles) - 1)
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.invalidate_terrain_textures()
        self._schedule_autosync()
        self.on_log("OK", f"已移除地表纹理槽 [{code}] 并重映射全图索引（剩余 {len(self._w3e.ground_tiles)}/16 槽）。")

    def _on_replace_tile_from_project(self) -> None:
        if self._w3e is None or not (0 <= self._tex_idx < len(self._w3e.ground_tiles)):
            return
        code = self._w3e.ground_tiles[self._tex_idx]
        blp_rel = self._resolve_tile_blp_rel(code)
        cfg = self.get_cfg()
        assets_dir = cfg.project_path / "assets" if cfg.project_dir else None
        res_dir = cfg.map_lni_dir / "resource" if cfg.map_name else None

        # 组装地表快捷预设列表（置顶 24 个热门中文预设 + 其余 Terrain.slk 原版地表）
        presets: List[Tuple[str, str, str]] = list(_GROUND_QUICK_PRESETS)
        seen_paths = {p[2].lower() for p in presets}
        if self._asset_loader is not None:
            for tid, tpath in self._asset_loader.get_terrain_slk().items():
                if tpath.lower() not in seen_paths:
                    seen_paths.add(tpath.lower())
                    stem = Path(tpath.replace("\\", "/")).stem
                    presets.append((tid, f"{stem} ({tid})", tpath))

        hint = f"目标槽位 [{code}] → 将替换魔兽原版路径：{blp_rel or '(未找到 Terrain.slk 路径)'}"
        dlg = _TexturePresetDialog(
            self,
            f"替换地表纹理 [{code}]",
            hint,
            presets,
            self._asset_loader,
            is_cliff=False,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if dlg.choose_batch_local:
            self._batch_replace_from_local_files(is_cliff=False)
            return
        if dlg.selected_theme_key:
            self._apply_full_tileset_theme(dlg.selected_theme_key)
            return

        blp_bytes: Optional[bytes] = None
        src_desc = ""
        src_path: Optional[Path] = None
        if dlg.choose_local_file:
            start_dir = str(
                assets_dir if (assets_dir and assets_dir.is_dir()) else (res_dir if (res_dir and res_dir.is_dir()) else cfg.project_path)
            )
            path, _ = QFileDialog.getOpenFileName(
                self,
                f"从本地选择地表纹理替换 [{code}]",
                start_dir,
                "纹理图片 (*.blp *.png *.tga *.jpg *.jpeg *.webp);;所有文件 (*.*)",
            )
            if not path:
                return
            src_path = Path(path)
            src_desc = src_path.name
            if not blp_rel:
                self.gl_view.set_custom_tex_override(code, str(src_path))
                self.on_log("WARN", f"未在 Terrain.slk 找到 [{code}] 的原版路径，仅应用编辑器预览。")
                self._rebuild_tool_options()
                return
            try:
                if src_path.suffix.lower() == ".blp":
                    blp_bytes = src_path.read_bytes()
                else:
                    blp_bytes = self._encode_local_texture(src_path, is_cliff=False)
            except Exception as exc:
                self.on_log("ERROR", f"读取或转换纹理 [{src_path.name}] 为 BLP1 失败: {exc}")
                return
        elif dlg.selected_mpq_blp:
            if not blp_rel:
                self.on_log("WARN", f"未找到 [{code}] 对应的魔兽原版路径，无法写入替换。")
                return
            blp_bytes = self._asset_loader.read_asset_bytes(dlg.selected_mpq_blp)
            src_desc = dlg.selected_label or Path(dlg.selected_mpq_blp.replace("\\", "/")).name
            if not blp_bytes:
                self.on_log("ERROR", f"从魔兽 MPQ 读取预设纹理失败: {dlg.selected_mpq_blp}")
                return
        else:
            return

        written = self._write_replaced_blp(blp_rel, blp_bytes, src_path=src_path)
        self.gl_view._custom_tex_overrides.pop(code, None)
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self.on_log("OK", f"已用 [{src_desc}] 替换地表 [{code}] 原版纹理 -> {' | '.join(written)}")
        self._rebuild_tool_options()

    def _write_replaced_blp(self, blp_rel: str, blp_bytes: bytes, src_path: Optional[Path] = None) -> List[str]:
        """将 BLP1 字节按魔兽原版相对路径同步写入项目 assets/、地图 resource/ 并登记 table/imp.ini。"""
        cfg = self.get_cfg()
        rel_p = self._safe_rel_path(blp_rel)
        if rel_p is None:
            self.on_log("ERROR", f"拒绝写入越界纹理路径: {blp_rel}")
            return []
        payload = bytes(blp_bytes) if isinstance(blp_bytes, (bytes, bytearray, memoryview)) else b""
        if not payload:
            self.on_log("ERROR", f"拒绝写入空纹理数据: {blp_rel}")
            return []
        rel_text = rel_p.as_posix()
        written: List[str] = []
        if cfg.project_dir:
            dst_assets = self._safe_destination(cfg.project_path / "assets", rel_text)
            if dst_assets is not None:
                dst_assets.parent.mkdir(parents=True, exist_ok=True)
                if src_path is None or src_path.resolve() != dst_assets:
                    dst_assets.write_bytes(payload)
                written.append(f"assets/{rel_text}")
        if cfg.map_name and cfg.map_lni_dir.is_dir():
            dst_res = self._safe_destination(cfg.map_lni_dir / "resource", rel_text)
            if dst_res is not None:
                dst_res.parent.mkdir(parents=True, exist_ok=True)
                if src_path is None or src_path.resolve() != dst_res:
                    dst_res.write_bytes(payload)
                self._update_imp_ini(cfg.map_lni_dir, rel_text, remove=False)
                written.append(f"resource/{rel_text} + imp.ini")
        if not written:
            self.on_log("ERROR", f"没有可写入的安全纹理目标: {rel_text}")
        return written

    def _batch_replace_from_local_files(self, is_cliff: bool = False) -> None:
        """多选本地贴图批量替换：优先按文件名智能匹配魔兽原版路径（兼容地表+悬崖混选），其余按顺序替换后续槽位。"""
        if self._w3e is None:
            return
        cfg = self.get_cfg()
        assets_dir = cfg.project_path / "assets" if cfg.project_dir else None
        res_dir = cfg.map_lni_dir / "resource" if cfg.map_name else None
        start_dir = str(
            assets_dir if (assets_dir and assets_dir.is_dir()) else (res_dir if (res_dir and res_dir.is_dir()) else cfg.project_path)
        )
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "多选贴图批量替换（支持 BLP/PNG/TGA/JPG，自动按文件名匹配原版路径或顺序填入）",
            start_dir,
            "纹理图片 (*.blp *.png *.tga *.jpg *.jpeg *.webp);;所有文件 (*.*)",
        )
        if not paths:
            return

        # 建立「原版文件名 stem -> (blp_rel, slot_code)」智能匹配表（覆盖当前地图所有地表 + 悬崖）
        stem_to_target: Dict[str, Tuple[str, str]] = {}
        for gcode in self._w3e.ground_tiles:
            rel = self._resolve_tile_blp_rel(gcode)
            if rel:
                stem_to_target[Path(rel.replace("\\", "/")).stem.lower()] = (rel, gcode)
                stem_to_target[gcode.lower()] = (rel, gcode)
        for ccode in (self._w3e.cliff_tiles or ["CLdi", "CLgr"]):
            rel = self._resolve_cliff_blp_rel(ccode)
            if rel:
                stem_to_target[Path(rel.replace("\\", "/")).stem.lower()] = (rel, ccode)
                stem_to_target[ccode.lower()] = (rel, ccode)

        if is_cliff:
            seq_codes = list(self._w3e.cliff_tiles or ["CLdi", "CLgr"])
            seq_idx = max(0, min(self._cliff_tex_idx, len(seq_codes) - 1))
        else:
            seq_codes = list(self._w3e.ground_tiles)
            seq_idx = max(0, min(self._tex_idx, len(seq_codes) - 1))

        replaced_cnt = 0
        details: List[str] = []
        used_rels: set[str] = set()
        for p_str in paths:
            src = Path(p_str)
            stem_l = src.stem.lower()
            target_rel: Optional[str] = None
            target_code: str = ""
            if stem_l in stem_to_target:
                target_rel, target_code = stem_to_target[stem_l]
            else:
                while seq_idx < len(seq_codes):
                    cand_code = seq_codes[seq_idx]
                    seq_idx += 1
                    cand_rel = self._resolve_cliff_blp_rel(cand_code) if is_cliff else self._resolve_tile_blp_rel(cand_code)
                    if cand_rel and cand_rel.lower() not in used_rels:
                        target_rel, target_code = cand_rel, cand_code
                        break
            if not target_rel:
                continue
            try:
                if src.suffix.lower() == ".blp":
                    blp_bytes = src.read_bytes()
                else:
                    blp_bytes = self._encode_local_texture(src, is_cliff=is_cliff)
            except Exception as exc:
                self.on_log("WARN", f"跳过无法转换的贴图 [{src.name}]: {exc}")
                continue
            self._write_replaced_blp(target_rel, blp_bytes, src_path=src)
            self.gl_view._custom_tex_overrides.pop(target_code, None)
            used_rels.add(target_rel.lower())
            replaced_cnt += 1
            details.append(f"{src.name}→{target_code}")

        if replaced_cnt > 0:
            self._invalidate_texture_caches()
            self.gl_view.invalidate_terrain_textures()
            self._rebuild_tool_options()
            self.on_log("OK", f"批量替换完成（共 {replaced_cnt} 张）：{', '.join(details[:8])}" + ("..." if len(details) > 8 else ""))
        else:
            self.on_log("WARN", "未替换任何贴图（可能超出当前槽位数量，可先点 ＋ 加槽后再批量替换）。")

    def _apply_full_tileset_theme(self, theme_key: str) -> None:
        """一键将当前地图全部地表槽与悬崖槽成套替换为指定魔兽原版主题风格。"""
        if self._w3e is None or theme_key not in _FULL_TILESET_THEMES:
            return
        t_label, g_sources, c_sources = _FULL_TILESET_THEMES[theme_key]
        cnt = 0
        for idx, gcode in enumerate(self._w3e.ground_tiles):
            dst_rel = self._resolve_tile_blp_rel(gcode)
            if not dst_rel or not g_sources:
                continue
            src_mpq = g_sources[idx % len(g_sources)]
            raw = self._asset_loader.read_asset_bytes(src_mpq)
            if raw:
                self._write_replaced_blp(dst_rel, raw)
                self.gl_view._custom_tex_overrides.pop(gcode, None)
                cnt += 1
        for idx, ccode in enumerate(self._w3e.cliff_tiles or ["CLdi", "CLgr"]):
            dst_rel = self._resolve_cliff_blp_rel(ccode)
            if not dst_rel or not c_sources:
                continue
            src_mpq = c_sources[idx % len(c_sources)]
            raw = self._asset_loader.read_asset_bytes(src_mpq)
            if raw:
                self._write_replaced_blp(dst_rel, raw)
                cnt += 1
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        if cnt:
            self._set_dirty(True)
            self._schedule_autosync()
        self.on_log("OK", f"已一键套用整套主题 [{t_label}]，共替换 {cnt} 项地表与悬崖原版纹理！")

    def _on_restore_tile_original(self) -> None:
        if self._w3e is None or not (0 <= self._tex_idx < len(self._w3e.ground_tiles)):
            return
        code = self._w3e.ground_tiles[self._tex_idx]
        blp_rel = self._resolve_tile_blp_rel(code)
        cfg = self.get_cfg()
        removed = False
        if code in self.gl_view._custom_tex_overrides:
            self.gl_view._custom_tex_overrides.pop(code, None)
            removed = True
        if blp_rel:
            for p in (
                self._safe_destination(cfg.project_path / "assets", blp_rel) if cfg.project_dir else None,
                self._safe_destination(cfg.map_lni_dir / "resource", blp_rel) if cfg.map_name else None,
            ):
                if p and p.is_file():
                    try:
                        p.unlink()
                        removed = True
                    except Exception as exc:
                        self.on_log("WARN", f"删除旧自定义资源失败 ({p.name}): {exc}")
            if cfg.map_name and cfg.map_lni_dir.is_dir():
                self._update_imp_ini(cfg.map_lni_dir, blp_rel, remove=True)
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        if removed:
            self.on_log("OK", f"已还原地表 [{code}] 为魔兽原版纹理（{blp_rel or code}）。")
        else:
            self.on_log("INFO", f"地表 [{code}] 当前已是魔兽原版纹理，无需还原。")

    def _select_cliff_idx(self, idx: int) -> None:
        self._cliff_tex_idx = max(0, idx)
        self._rebuild_tool_options()

    @staticmethod
    def _cliff_display_name(cid: str) -> str:
        suf = cid[-2:].lower()
        name_map = {
            "di": "泥土悬崖",
            "gr": "草地悬崖",
            "sn": "雪地悬崖",
            "de": "荒漠悬崖",
            "sq": "方砖悬崖",
            "lb": "砖石悬崖",
            "rb": "冰砖悬崖",
            "rd": "深渊悬崖",
            "dt": "暗砖悬崖",
        }
        return name_map.get(suf, "悬崖")

    def _resolve_cliff_blp_rel(self, cid: str) -> Optional[str]:
        c_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
        info = c_slk.get(cid)
        if info and info.get("tex"):
            return info["tex"]
        return r"ReplaceableTextures\Cliff\Cliff1.blp" if cid.endswith("gr") else r"ReplaceableTextures\Cliff\Cliff0.blp"

    def _is_cliff_replaced(self, cid: str) -> bool:
        blp_rel = self._resolve_cliff_blp_rel(cid)
        if not blp_rel:
            return False
        cfg = self.get_cfg()
        for base in (
            cfg.project_path / "assets" if cfg.project_dir else None,
            cfg.map_lni_dir / "resource" if cfg.map_name else None,
            cfg.map_lni_dir / "map" if cfg.map_name else None,
        ):
            if base is not None:
                destination = self._safe_destination(base, blp_rel)
                if destination is not None and destination.is_file():
                    return True
        return False

    def _make_cliff_icon(self, cid: str) -> QIcon:
        from PIL import Image
        blp_path = self._resolve_cliff_blp_rel(cid)
        if blp_path and self._asset_loader is not None:
            im = self._asset_loader.load_blp(blp_path)
            if im is not None:
                ic = im.convert("RGB")
                w, h = ic.size
                crop = ic.crop((0, 0, min(128, w), min(128, h))) if (w >= 128 and h >= 128) else ic
                sm = crop.resize((24, 24), Image.Resampling.BILINEAR)
                qimg = QImage(sm.tobytes("raw", "RGB"), 24, 24, 24 * 3, QImage.Format.Format_RGB888).copy()
                return QIcon(QPixmap.fromImage(qimg))
        pm = QPixmap(24, 24)
        pm.fill(QColor(115, 108, 98))
        return QIcon(pm)

    def _on_add_cliff_slot(self) -> None:
        if self._w3e is None:
            return
        if len(self._w3e.cliff_tiles) >= 16:
            QMessageBox.information(self, "已达上限", "魔兽3 单张地图最多支持 16 个悬崖类型槽。")
            return
        c_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
        cands = [c for c in c_slk.keys() if c not in self._w3e.cliff_tiles]
        if not cands:
            QMessageBox.information(self, "提示", "所有魔兽原版悬崖类型均已添加。")
            return
        opts = [f"{c} — {self._cliff_display_name(c)} ({c_slk[c].get('model_dir', 'Cliffs')})" for c in cands]
        picked, ok = QInputDialog.getItem(self, "新增悬崖类型槽", "选择要加入地图的悬崖类型:", opts, 0, False)
        if not ok or not picked:
            return
        cid = picked.split(" — ", 1)[0].strip()
        self._push_undo()
        self._w3e.cliff_tiles.append(cid)
        self._w3e.custom_tileset = 1
        self._cliff_tex_idx = len(self._w3e.cliff_tiles) - 1
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.invalidate_terrain_textures()
        self._schedule_autosync()
        self.on_log("OK", f"已为地图新增悬崖类型槽 [{cid}]（当前共 {len(self._w3e.cliff_tiles)} 槽）。")

    def _on_remove_cliff_slot(self) -> None:
        if self._w3e is None or not (0 <= self._cliff_tex_idx < len(self._w3e.cliff_tiles)):
            return
        if len(self._w3e.cliff_tiles) <= 1:
            QMessageBox.information(self, "无法移除", "地图至少需要保留 1 个悬崖类型槽。")
            return
        del_idx = self._cliff_tex_idx
        cid = self._w3e.cliff_tiles[del_idx]
        self._push_undo()
        self._w3e.cliff_tiles.pop(del_idx)
        cl = self._w3e.cliff_and_layers
        max_c = len(self._w3e.cliff_tiles) - 1
        fallback_idx = min(max_c, max(0, del_idx - 1))
        for i in range(len(cl)):
            b = cl[i]
            c = (b >> 4) & 0x0F
            if c == 15:
                continue  # 保留魔兽默认悬崖哨兵 15
            if c == del_idx:
                nc = fallback_idx
            elif c > del_idx:
                nc = min(max_c, c - 1)
            else:
                nc = min(max_c, c)
            if nc != c:
                cl[i] = (nc << 4) | (b & 0x0F)
        self._w3e.custom_tileset = 1
        self._cliff_tex_idx = min(self._cliff_tex_idx, len(self._w3e.cliff_tiles) - 1)
        self._set_dirty(True)
        self._rebuild_tool_options()
        self.gl_view.invalidate_terrain_textures()
        self._schedule_autosync()
        self.on_log("OK", f"已移除悬崖类型槽 [{cid}] 并重映射全图索引（剩余 {len(self._w3e.cliff_tiles)} 槽）。")

    def _on_replace_cliff_from_project(self) -> None:
        if self._w3e is None:
            return
        ctiles = self._w3e.cliff_tiles or ["CLdi", "CLgr"]
        if not (0 <= self._cliff_tex_idx < len(ctiles)):
            return
        cid = ctiles[self._cliff_tex_idx]
        blp_rel = self._resolve_cliff_blp_rel(cid)
        if not blp_rel:
            return
        cfg = self.get_cfg()
        assets_dir = cfg.project_path / "assets" if cfg.project_dir else None
        res_dir = cfg.map_lni_dir / "resource" if cfg.map_name else None

        hint = f"目标悬崖 [{cid}] → 将替换魔兽原版路径：{blp_rel}"
        dlg = _TexturePresetDialog(
            self,
            f"替换悬崖纹理 [{cid}]",
            hint,
            _CLIFF_QUICK_PRESETS,
            self._asset_loader,
            is_cliff=True,
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if dlg.choose_batch_local:
            self._batch_replace_from_local_files(is_cliff=True)
            return
        if dlg.selected_theme_key:
            self._apply_full_tileset_theme(dlg.selected_theme_key)
            return

        blp_bytes: Optional[bytes] = None
        src_desc = ""
        src_path: Optional[Path] = None
        if dlg.choose_local_file:
            start_dir = str(
                assets_dir if (assets_dir and assets_dir.is_dir()) else (res_dir if (res_dir and res_dir.is_dir()) else cfg.project_path)
            )
            path, _ = QFileDialog.getOpenFileName(
                self,
                f"从本地选择悬崖纹理替换 [{cid}]",
                start_dir,
                "纹理图片 (*.blp *.png *.tga *.jpg *.jpeg *.webp);;所有文件 (*.*)",
            )
            if not path:
                return
            src_path = Path(path)
            src_desc = src_path.name
            try:
                if src_path.suffix.lower() == ".blp":
                    blp_bytes = src_path.read_bytes()
                else:
                    blp_bytes = self._encode_local_texture(src_path, is_cliff=True)
            except Exception as exc:
                self.on_log("ERROR", f"读取或转换悬崖纹理 [{src_path.name}] 为 BLP1 失败: {exc}")
                return
        elif dlg.selected_mpq_blp:
            blp_bytes = self._asset_loader.read_asset_bytes(dlg.selected_mpq_blp)
            src_desc = dlg.selected_label or Path(dlg.selected_mpq_blp.replace("\\", "/")).name
            if not blp_bytes:
                self.on_log("ERROR", f"从魔兽 MPQ 读取悬崖预设失败: {dlg.selected_mpq_blp}")
                return
        else:
            return

        # 若选择的是魔兽原版悬崖预设：同步将当前槽位 ID 切换为对应的 CliffTypes.slk 真 ID（如 CLgr -> CDsq / CXsq / CYsq），
        # 使 3D 悬崖模型自动切换为工整的 CityCliffs 城墙、且边缘地表自动切换为对应方砖（不再歪七扭八也不残留绿草边）
        gt_note = ""
        cliff_slk = self._asset_loader.get_cliff_slk() if self._asset_loader is not None else {}
        new_cid = cid
        if dlg.selected_mpq_blp and dlg.selected_code:
            if dlg.selected_code in cliff_slk:
                new_cid = dlg.selected_code
            else:
                parts = dlg.selected_code.split("_", 1)
                t_ch, suf = (parts[0], parts[1]) if len(parts) == 2 else ("L", parts[0])
                suf_low = suf.lower() + ".blp"
                for scid, sinfo in cliff_slk.items():
                    if len(scid) == 4 and scid[0] == "C" and scid[1].upper() == t_ch.upper() and sinfo.get("tex", "").lower().endswith(suf_low):
                        new_cid = scid
                        break

        if not self._w3e.cliff_tiles:
            self._w3e.cliff_tiles = list(ctiles)
            self._w3e.custom_tileset = 1
            self._set_dirty(True)
            self._schedule_autosync()
        if new_cid != cid and new_cid not in ctiles:
            self._push_undo()
            self._w3e.cliff_tiles[self._cliff_tex_idx] = new_cid
            self._w3e.custom_tileset = 1
            cid = new_cid
            blp_rel = self._resolve_cliff_blp_rel(cid) or blp_rel
            self._set_dirty(True)
            self._schedule_autosync()
            mdir = cliff_slk.get(cid, {}).get("model_dir", "Cliffs")
            gt_c = cliff_slk.get(cid, {}).get("ground_tile", "")
            gt_note = f"（已自动切换为 [{cid}]，模型={mdir}，边缘地表={gt_c}）"

        self._write_replaced_blp(blp_rel, blp_bytes, src_path=src_path)

        # 若未切换悬崖 ID（例如目标 ID 已存在槽位中）但勾选了同步边缘地表，仍联动替换原槽位 ground_tile
        dst_gt = cliff_slk.get(cid, {}).get("ground_tile", "")
        if not gt_note and dlg.selected_mpq_blp and dlg.sync_cliff_ground and dst_gt:
            src_gt = cliff_slk.get(new_cid, {}).get("ground_tile", "")
            dst_gt_blp = self._resolve_tile_blp_rel(dst_gt)
            src_gt_blp = self._resolve_tile_blp_rel(src_gt) if src_gt else None
            if dst_gt_blp and src_gt_blp and dst_gt != src_gt:
                gt_bytes = self._asset_loader.read_asset_bytes(src_gt_blp)
                if gt_bytes:
                    self._write_replaced_blp(dst_gt_blp, gt_bytes)
                    self.gl_view._custom_tex_overrides.pop(dst_gt, None)
                    gt_note = f"（并同步替换边缘关联地表 [{dst_gt}] ← [{src_gt}]）"
        elif dlg.choose_local_file and dst_gt:
            gt_note = f"（提示：悬崖 [{cid}] 边缘关联地表为 [{dst_gt}]，如需替换边缘草地可在「纹理」面板替换 [{dst_gt}]）"

        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        self.on_log("OK", f"已用 [{src_desc}] 替换悬崖 [{cid}] 原版纹理 -> {blp_rel}{gt_note}")

    def _on_restore_cliff_original(self) -> None:
        if self._w3e is None:
            return
        ctiles = self._w3e.cliff_tiles or ["CLdi", "CLgr"]
        if not (0 <= self._cliff_tex_idx < len(ctiles)):
            return
        cid = ctiles[self._cliff_tex_idx]
        blp_rel = self._resolve_cliff_blp_rel(cid)
        cfg = self.get_cfg()
        removed = False
        if blp_rel:
            for p in (
                self._safe_destination(cfg.project_path / "assets", blp_rel) if cfg.project_dir else None,
                self._safe_destination(cfg.map_lni_dir / "resource", blp_rel) if cfg.map_name else None,
            ):
                if p and p.is_file():
                    try:
                        p.unlink()
                        removed = True
                    except Exception as exc:
                        self.on_log("WARN", f"删除旧自定义资源失败 ({p.name}): {exc}")
            if cfg.map_name and cfg.map_lni_dir.is_dir():
                self._update_imp_ini(cfg.map_lni_dir, blp_rel, remove=True)
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        if removed:
            self.on_log("OK", f"已还原悬崖 [{cid}] 为魔兽原版纹理（{blp_rel or cid}）。")
        else:
            self.on_log("INFO", f"悬崖 [{cid}] 当前已是魔兽原版纹理，无需还原。")

    def _on_switch_cliff_slot_id(self) -> None:
        if self._w3e is None or self._asset_loader is None:
            return
        ctiles = self._w3e.cliff_tiles or ["CLdi", "CLgr"]
        if not (0 <= self._cliff_tex_idx < len(ctiles)):
            return
        old_cid = ctiles[self._cliff_tex_idx]
        new_cid = str(self._cmb_cliff_target_id.currentData() or "").strip() if hasattr(self, "_cmb_cliff_target_id") else ""
        if not new_cid or new_cid == old_cid:
            return
        if new_cid in ctiles:
            self.on_log("WARN", f"悬崖槽位中已存在 [{new_cid}]，请直接选中该槽位。")
            return
        self._push_undo()
        self._w3e.cliff_tiles[self._cliff_tex_idx] = new_cid
        self._w3e.custom_tileset = 1
        self._set_dirty(True)
        self._schedule_autosync()
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        cinfo = self._asset_loader.get_cliff_slk().get(new_cid, {})
        self.on_log(
            "OK",
            f"已将悬崖槽 [{old_cid}] 切换为 [{new_cid}]（模型={cinfo.get('model_dir', 'Cliffs')}，边缘地表={cinfo.get('ground_tile', '')}，游戏内 100% 同步生效）。",
        )

    def _on_replace_cliff_edge_ground_blp(self) -> None:
        if self._w3e is None or self._asset_loader is None:
            return
        ctiles = self._w3e.cliff_tiles or ["CLdi", "CLgr"]
        if not (0 <= self._cliff_tex_idx < len(ctiles)):
            return
        cid = ctiles[self._cliff_tex_idx]
        cinfo = self._asset_loader.get_cliff_slk().get(cid, {})
        dst_gt = cinfo.get("ground_tile", "")
        src_gt = str(self._cmb_cliff_gt.currentData() or "").strip() if hasattr(self, "_cmb_cliff_gt") else ""
        if not dst_gt or not src_gt:
            return
        dst_blp = self._resolve_tile_blp_rel(dst_gt)
        src_blp = self._resolve_tile_blp_rel(src_gt)
        if not dst_blp or not src_blp:
            self.on_log("ERROR", f"未在 Terrain.slk 找到 [{dst_gt}] 或 [{src_gt}] 的原版贴图路径。")
            return
        blp_bytes = self._asset_loader.read_asset_bytes(src_blp)
        if not blp_bytes:
            self.on_log("ERROR", f"无法从魔兽 MPQ 读取源地表贴图：{src_blp}")
            return
        self._write_replaced_blp(dst_blp, blp_bytes)
        self.gl_view._custom_tex_overrides.pop(dst_gt, None)
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        self.on_log(
            "OK",
            f"已用 [{src_gt}] 替换悬崖 [{cid}] 的边缘地表 [{dst_gt}] -> resource\\{dst_blp}（魔兽 1.27a 游戏内与编辑器 100% 同步去草）。",
        )

    def _on_restore_cliff_edge_ground_blp(self) -> None:
        if self._w3e is None or self._asset_loader is None:
            return
        ctiles = self._w3e.cliff_tiles or ["CLdi", "CLgr"]
        if not (0 <= self._cliff_tex_idx < len(ctiles)):
            return
        cid = ctiles[self._cliff_tex_idx]
        dst_gt = self._asset_loader.get_cliff_slk().get(cid, {}).get("ground_tile", "")
        dst_blp = self._resolve_tile_blp_rel(dst_gt) if dst_gt else None
        cfg = self.get_cfg()
        removed = False
        if dst_blp:
            for base in (
                cfg.map_lni_dir / "resource" if cfg.map_name else None,
                cfg.project_path / "assets" if cfg.project_dir else None,
            ):
                if base is None:
                    continue
                p = self._safe_destination(base, dst_blp)
                if p is None:
                    continue
                if p.is_file():
                    try:
                        p.unlink()
                        removed = True
                    except Exception as exc:
                        self.on_log("WARN", f"删除旧自定义资源失败 ({p.name}): {exc}")
            if cfg.map_name and cfg.map_lni_dir.is_dir():
                self._update_imp_ini(cfg.map_lni_dir, dst_blp, remove=True)
        self._invalidate_texture_caches()
        self.gl_view.invalidate_terrain_textures()
        self._rebuild_tool_options()
        if removed:
            self.on_log("OK", f"已还原悬崖 [{cid}] 边缘地表 [{dst_gt}] 为魔兽原版贴图。")
        else:
            self.on_log("INFO", f"悬崖 [{cid}] 边缘地表 [{dst_gt}] 当前已是魔兽原版贴图。")
