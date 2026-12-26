# -*- coding: utf-8 -*-
"""
ui/u18_layout_binding.py — 通用 `.ui.json` 运行时布局绑定与热重载注册表（零 gameplay 耦合）

职责：
1. 自动扫描并加载 `src/ui_layouts/*.ui.json`（与 PY作图小助手 UI 设计器完全共用同一份布局源）；
2. 将 `.ui.json` 中每个 `panel` 的 9 锚点坐标 `(x, y, w, h)`、显隐、透明度、内边距、背景贴图、
   弹窗暗幕/动画，以及子控件（按钮/槽位/进度条/小地图/3D视口/横幅/按钮组/页签）尺寸与样式，
   直接应用到 `imgui_overlay.set_window()` 的真实局内窗口；
3. 支持两类实时更新：
   - 磁盘热重载：小助手保存 `src/ui_layouts/*.ui.json` 后自动检测 mtime 并在 0.5s 内刷新局内真实 UI；
   - 15679 实时联调：`studio_bridge` 收到 `ui_live_update` 时直接覆写内存布局并原地重排当前激活的真实窗口，
     不再额外叠加重复的幽灵预览窗口。
"""
from __future__ import annotations

import copy
import json
import math
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from ui.u17_ui_assets import _SKIN_SPECS, skin_props

_SRC_ROOT = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _SRC_ROOT.parent if _SRC_ROOT.name.lower() == "src" else _SRC_ROOT
_DEFAULT_LAYOUTS_DIR = _SRC_ROOT / "ui_layouts"

_ANCHOR_FACTORS: Dict[str, Tuple[float, float]] = {
    "top_left": (0.0, 0.0),
    "top_center": (0.5, 0.0),
    "top_right": (1.0, 0.0),
    "center_left": (0.0, 0.5),
    "center": (0.5, 0.5),
    "center_right": (1.0, 0.5),
    "bottom_left": (0.0, 1.0),
    "bottom_center": (0.5, 1.0),
    "bottom_right": (1.0, 1.0),
}

# 反查 ui_skin_v2 文件名 -> 9-slice 切片参数，防止设计器保存普通 bg_texture 后丢失 9-slice
_SKIN_FILE_TO_KEY: Dict[str, str] = {
    str(spec[0]).lower(): key for key, spec in _SKIN_SPECS.items()
}


def _safe_float(value: Any, default: float = 0.0, minimum: Optional[float] = None) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        result = default
    if not math.isfinite(result):
        result = default
    if minimum is not None:
        result = max(minimum, result)
    return result


def _resolve_abs_rect(
    x: float,
    y: float,
    w: float,
    h: float,
    anchor: str = "top_left",
    canvas_w: float = 1920.0,
    canvas_h: float = 1080.0,
) -> Tuple[float, float, float, float]:
    fx, fy = _ANCHOR_FACTORS.get(str(anchor or "top_left"), (0.0, 0.0))
    x = _safe_float(x, 0.0, 0.0)
    y = _safe_float(y, 0.0, 0.0)
    w = _safe_float(w, 100.0, 8.0)
    h = _safe_float(h, 28.0, 8.0)
    canvas_w = _safe_float(canvas_w, 1920.0, 8.0)
    canvas_h = _safe_float(canvas_h, 1080.0, 8.0)
    ax = fx * (canvas_w - w) + x
    ay = fy * (canvas_h - h) + y
    return (round(ax, 1), round(ay, 1), round(w, 1), round(h, 1))


_ASSET_PATH_CACHE: Dict[str, str] = {}


def _resolve_asset_path(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
    cache_key = f"{env_assets}|{s}" if env_assets else s
    cached = _ASSET_PATH_CACHE.get(cache_key)
    if cached is not None:
        return cached
    low = s.lower()
    if low.startswith(("replaceabletextures\\", "replaceabletextures/", "ui\\", "textures\\", "units\\")):
        _ASSET_PATH_CACHE[cache_key] = s
        return s
    p = Path(s)
    if p.is_absolute():
        res = str(p)
        _ASSET_PATH_CACHE[cache_key] = res
        return res
    norm = s.replace("\\", "/")
    # 剥离 "src/assets/" 或 "assets/" 前缀以兼容发布版 WAR3PY_ASSETS_DIR (src_assets.zip 解压目录)
    stripped = norm
    for prefix in ("src/assets/", "assets/"):
        if stripped.lower().startswith(prefix):
            stripped = stripped[len(prefix) :]
            break
    if env_assets:
        env_root = Path(env_assets)
        for rel in (stripped, norm):
            cand = env_root / rel
            if cand.is_file():
                res = str(cand)
                _ASSET_PATH_CACHE[cache_key] = res
                return res
    for r, rel in (
        (_PROJECT_ROOT, norm),
        (_PROJECT_ROOT / "assets", stripped),
        (_SRC_ROOT / "assets", stripped),
    ):
        cand = r / rel
        if cand.is_file():
            res = str(cand)
            _ASSET_PATH_CACHE[cache_key] = res
            return res
    _ASSET_PATH_CACHE[cache_key] = s
    return s


def _clone_widget_list(widgets: List[Any], _depth: int = 0) -> List[Any]:
    """轻量克隆控件列表：仅复制布局覆写会就地改写的顶层字典与 clip_box.children，跳过只读 tooltip_rich 等深层对象，比 copy.deepcopy 快 10~20 倍。"""
    if _depth > 128:
        return []
    out: List[Any] = []
    for w in widgets:
        if isinstance(w, dict):
            wc = dict(w)
            ch = wc.get("children")
            if isinstance(ch, list):
                wc["children"] = _clone_widget_list(ch, _depth + 1)
            out.append(wc)
        else:
            out.append(w)
    return out


def _clone_window_spec(raw_spec: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(raw_spec, dict):
        return {}
    spec = dict(raw_spec)
    ws = spec.get("widgets")
    if isinstance(ws, list):
        spec["widgets"] = _clone_widget_list(ws)
    return spec


def _norm_path_key(p: str) -> str:
    return str(p or "").strip().replace("\\", "/").lower()


class _PanelBinding:
    __slots__ = ("panel_id", "layout_id", "rect", "anchor", "visible", "props", "children_by_id", "child_local_rects")

    def __init__(
        self,
        panel_id: str,
        layout_id: str,
        rect: Tuple[float, float, float, float],
        visible: bool,
        props: Dict[str, Any],
        children_by_id: Dict[str, Dict[str, Any]],
        child_local_rects: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
        anchor: str = "top_left",
    ) -> None:
        self.panel_id = panel_id
        self.layout_id = layout_id
        self.rect = rect
        self.anchor = str(anchor or "top_left")
        self.visible = visible
        self.props = props
        self.children_by_id = children_by_id
        self.child_local_rects = dict(child_local_rects or {})


class UILayoutBindingRegistry:
    """运行期 `.ui.json` 布局绑定与热更新注册表。"""

    def __init__(self, layouts_dir: Optional[Path] = None) -> None:
        self._dir: Path = Path(layouts_dir) if layouts_dir is not None else _DEFAULT_LAYOUTS_DIR
        self._enabled: bool = True
        self._loaded: bool = False
        self._file_mtimes: Dict[str, int] = {}
        self._last_scan_ts: float = 0.0
        self._panels: Dict[str, _PanelBinding] = {}
        self._live_panels: Dict[str, _PanelBinding] = {}
        self._root_widgets: Dict[str, Tuple[Dict[str, Any], Tuple[float, float, float, float]]] = {}
        self._live_root_widgets: Dict[str, Tuple[Dict[str, Any], Tuple[float, float, float, float]]] = {}
        self._listeners: List[Callable[[], None]] = []
        self._layout_version: int = 0
        self._apply_cache: Dict[Tuple[str, int, str], Dict[str, Any]] = {}
        self._cache_hits: int = 0
        self._cache_misses: int = 0
        self._cache_lock = threading.RLock()

    @property
    def layouts_dir(self) -> Path:
        return self._dir

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def cache_hits(self) -> int:
        return self._cache_hits

    @property
    def cache_misses(self) -> int:
        return self._cache_misses

    @property
    def cache_size(self) -> int:
        return len(self._apply_cache)

    def _invalidate_apply_cache(self) -> None:
        with self._cache_lock:
            self._layout_version += 1
            self._apply_cache.clear()

    def reset(self) -> None:
        """Reset loaded layouts, live overrides and frame-application caches."""
        self._panels.clear()
        self._live_panels.clear()
        self._root_widgets.clear()
        self._live_root_widgets.clear()
        self._file_mtimes.clear()
        self._loaded = False
        self._last_scan_ts = 0.0
        self._cache_hits = 0
        self._cache_misses = 0
        self._invalidate_apply_cache()

    def set_enabled(self, flag: bool) -> None:
        value = bool(flag)
        if value != self._enabled:
            self._enabled = value
            self._invalidate_apply_cache()

    def set_layouts_dir(self, path: Path) -> None:
        self._dir = Path(path) if path is not None else _DEFAULT_LAYOUTS_DIR
        self._invalidate_apply_cache()
        self.reload()

    def on_change(self, callback: Callable[[], None]) -> None:
        if callback not in self._listeners:
            self._listeners.append(callback)

    def off_change(self, callback: Callable[[], None]) -> None:
        self._listeners = [fn for fn in self._listeners if fn is not callback]

    def _notify_change(self) -> None:
        for fn in list(self._listeners):
            try:
                fn()
            except Exception:
                pass

    def _ensure_loaded(self) -> None:
        if not self._loaded:
            self.reload(notify=False)

    def _parse_doc_panels(
        self,
        doc: Dict[str, Any],
        fallback_layout_id: str = "",
        *,
        out_root_widgets: Optional[Dict[str, Tuple[Dict[str, Any], Tuple[float, float, float, float]]]] = None,
    ) -> Dict[str, _PanelBinding]:
        out: Dict[str, _PanelBinding] = {}
        if not isinstance(doc, dict):
            return out
        lid = str(doc.get("id") or fallback_layout_id or "")
        canvas = doc.get("canvas") if isinstance(doc.get("canvas"), dict) else {}
        cw = _safe_float(canvas.get("width", doc.get("canvas_w", 1920)), 1920.0, 8.0)
        ch = _safe_float(canvas.get("height", doc.get("canvas_h", 1080)), 1080.0, 8.0)
        widgets = doc.get("widgets") if isinstance(doc.get("widgets"), list) else []

        by_id: Dict[str, Dict[str, Any]] = {}
        panel_ids: set[str] = set()
        panel_nodes: List[Dict[str, Any]] = []
        for node in widgets:
            if not isinstance(node, dict):
                continue
            nid = str(node.get("id") or "")
            if nid:
                by_id[nid] = node
            if str(node.get("type") or "") == "panel":
                panel_nodes.append(node)
                if nid:
                    panel_ids.add(nid)

        abs_rects: Dict[str, Tuple[float, float, float, float]] = {}

        def _get_abs(nid: str, visiting: set[str]) -> Tuple[float, float, float, float]:
            if nid in abs_rects:
                return abs_rects[nid]
            node = by_id[nid]
            pid = str(node.get("parent") or "")
            if pid and pid in by_id and pid != nid and pid not in visiting:
                visiting.add(nid)
                px, py, pw, ph = _get_abs(pid, visiting)
                visiting.discard(nid)
                cx, cy, cw_n, ch_n = _resolve_abs_rect(
                    _safe_float(node.get("x", 0.0)),
                    _safe_float(node.get("y", 0.0)),
                    _safe_float(node.get("w", 100.0), 100.0, 8.0),
                    _safe_float(node.get("h", 28.0), 28.0, 8.0),
                    str(node.get("anchor") or "top_left"),
                    pw,
                    ph,
                )
                rect = (round(px + cx, 1), round(py + cy, 1), cw_n, ch_n)
            else:
                rect = _resolve_abs_rect(
                    _safe_float(node.get("x", 0.0)),
                    _safe_float(node.get("y", 0.0)),
                    _safe_float(node.get("w", 100.0), 100.0, 8.0),
                    _safe_float(node.get("h", 28.0), 28.0, 8.0),
                    str(node.get("anchor") or "top_left"),
                    cw,
                    ch,
                )
            abs_rects[nid] = rect
            return rect

        for nid in by_id:
            _get_abs(nid, set())

        children_map: Dict[str, Dict[str, Dict[str, Any]]] = {}
        child_local_map: Dict[str, Dict[str, Tuple[float, float, float, float]]] = {}
        for node in widgets:
            if not isinstance(node, dict) or str(node.get("type") or "") == "panel":
                continue
            wid = str(node.get("id") or "")
            if not wid:
                continue
            cur_p = str(node.get("parent") or "")
            seen: set[str] = set()
            while cur_p and cur_p not in panel_ids and cur_p not in seen:
                seen.add(cur_p)
                pnode = by_id.get(cur_p)
                cur_p = str(pnode.get("parent") or "") if pnode else ""
            if cur_p in panel_ids:
                children_map.setdefault(cur_p, {})[wid] = node
                ax, ay, aw, ah = abs_rects[wid]
                px, py, _pw, _ph = abs_rects[cur_p]
                child_local_map.setdefault(cur_p, {})[wid] = (round(ax - px, 1), round(ay - py, 1), aw, ah)
            elif out_root_widgets is not None:
                out_root_widgets[wid] = (node, abs_rects[wid])

        for p in panel_nodes:
            pid = str(p.get("id") or "").strip()
            if not pid:
                continue
            rect = abs_rects[pid]
            out[pid] = _PanelBinding(
                panel_id=pid,
                layout_id=lid,
                rect=rect,
                visible=bool(p.get("visible", True)),
                props=dict(p.get("props") or {}),
                children_by_id=children_map.get(pid, {}),
                child_local_rects=child_local_map.get(pid, {}),
                anchor=str(p.get("anchor") or "top_left"),
            )
        return out

    def reload(self, *, notify: bool = True) -> int:
        """重新加载 `src/ui_layouts/*.ui.json`（开发期读磁盘，发布版回退 `ui_layouts` 包内存 VFS）。"""
        self._loaded = True
        self._panels.clear()
        self._root_widgets.clear()
        self._file_mtimes.clear()
        _ASSET_PATH_CACHE.clear()
        self._invalidate_apply_cache()
        loaded_from_disk = False
        try:
            layout_files = sorted(self._dir.glob("*.ui.json")) if self._dir.is_dir() else []
        except (OSError, ValueError):
            layout_files = []
        for fp in layout_files:
            try:
                st = fp.stat()
                self._file_mtimes[str(fp)] = int(st.st_mtime_ns)
                doc = json.loads(fp.read_text(encoding="utf-8-sig"))
                if not isinstance(doc, dict):
                    continue
                parsed = self._parse_doc_panels(doc, fallback_layout_id=fp.name[:-8], out_root_widgets=self._root_widgets)
                self._panels.update(parsed)
                loaded_from_disk = loaded_from_disk or bool(parsed)
            except Exception:
                continue
        if not loaded_from_disk:
            try:
                import ui_layouts as _uil_pkg

                for lid in _uil_pkg.list_layout_names():
                    try:
                        doc = json.loads(_uil_pkg.read_layout_text(lid))
                        if not isinstance(doc, dict):
                            continue
                        parsed = self._parse_doc_panels(doc, fallback_layout_id=lid, out_root_widgets=self._root_widgets)
                        self._panels.update(parsed)
                    except Exception:
                        continue
            except Exception:
                pass
        self._last_scan_ts = time.monotonic()
        if notify:
            self._notify_change()
        return len(self._panels)

    def poll_hot_reload(self, interval_sec: float = 2.0) -> bool:
        """轻量轮询 `src/ui_layouts/*.ui.json` 的 mtime 变更，若小助手保存了文件则自动热重载。"""
        if not self._enabled:
            return False
        now = time.monotonic()
        if not self._loaded:
            self.reload(notify=False)
            return False
        if (now - self._last_scan_ts) < max(0.05, _safe_float(interval_sec, 2.0)):
            return False
        self._last_scan_ts = now
        try:
            directory_exists = self._dir.is_dir()
        except (OSError, ValueError):
            directory_exists = False
        if not directory_exists:
            return False
        cur: Dict[str, int] = {}
        try:
            with os.scandir(self._dir) as it:
                for entry in it:
                    if entry.name.endswith(".ui.json") and entry.is_file():
                        cur[entry.path] = int(entry.stat().st_mtime_ns)
        except Exception:
            return False
        if cur != self._file_mtimes:
            # 磁盘文件发生实质更新（如设计器 Ctrl+S 保存）时，清理可能残留的 15679 实时覆写，
            # 避免旧的实时内存快照遮蔽刚保存的新布局
            changed_lids = {
                Path(fp).name[:-8]
                for fp in (set(cur.keys()) | set(self._file_mtimes.keys()))
                if cur.get(fp) != self._file_mtimes.get(fp) and Path(fp).name.endswith(".ui.json")
            }
            if changed_lids and self._live_panels:
                for pid in [k for k, b in self._live_panels.items() if b.layout_id in changed_lids]:
                    self._live_panels.pop(pid, None)
                self._live_root_widgets.clear()
            self.reload(notify=True)
            return True
        return False

    def apply_live_doc(self, doc: Dict[str, Any]) -> List[str]:
        """接收 15679 局内实时联调推送的 .ui.json，更新内存布局并返回命中的 panel_id 列表。"""
        self._ensure_loaded()
        live_roots: Dict[str, Tuple[Dict[str, Any], Tuple[float, float, float, float]]] = {}
        parsed = self._parse_doc_panels(doc, out_root_widgets=live_roots)
        if not parsed:
            return []
        self._live_panels.update(parsed)
        self._live_root_widgets.update(live_roots)
        self._invalidate_apply_cache()
        self._notify_change()
        return list(parsed.keys())

    def clear_live_overrides(self, layout_id: str = "") -> int:
        """清除 15679 实时联调内存覆写（回退到磁盘 `.ui.json`）。"""
        if not layout_id:
            n = len(self._live_panels)
            self._live_panels.clear()
            self._live_root_widgets.clear()
            self._invalidate_apply_cache()
            if n:
                self._notify_change()
            return n
        drop = [pid for pid, b in self._live_panels.items() if b.layout_id == layout_id]
        for pid in drop:
            self._live_panels.pop(pid, None)
        if drop:
            self._live_root_widgets.clear()
            self._invalidate_apply_cache()
            self._notify_change()
        return len(drop)

    def has_panel(self, panel_id: str) -> bool:
        self._ensure_loaded()
        return panel_id in self._live_panels or panel_id in self._panels

    def list_panel_ids(self) -> List[str]:
        self._ensure_loaded()
        return sorted(set(self._panels.keys()) | set(self._live_panels.keys()))

    def get_binding(self, panel_id: str) -> Optional[_PanelBinding]:
        if not self._enabled:
            return None
        self._ensure_loaded()
        return self._live_panels.get(panel_id) or self._panels.get(panel_id)

    def get_panel_rect(
        self,
        panel_id: str,
        default: Tuple[float, float, float, float],
    ) -> Tuple[float, float, float, float]:
        b = self.get_binding(panel_id)
        return b.rect if b is not None else default

    def _apply_widget_overrides(
        self,
        widgets: List[Dict[str, Any]],
        child_map: Dict[str, Dict[str, Any]],
        child_local_rects: Optional[Dict[str, Tuple[float, float, float, float]]] = None,
        panel_origin: Tuple[float, float] = (0.0, 0.0),
        in_child_container: bool = False,
        container_origin: Tuple[float, float] = (0.0, 0.0),
        window_dynamic_style: bool = False,
    ) -> None:
        if not widgets:
            return
        local_rects = child_local_rects or {}
        for idx, w in enumerate(widgets):
            if not isinstance(w, dict):
                continue
            w_dyn = bool(w.pop("dynamic_style", False)) or window_dynamic_style
            wtype = str(w.get("type") or "")
            wid = str(w.get("id") or "")
            if wtype == "clip_box":
                cb_origin = container_origin
                if wid and wid in child_map:
                    cnode = child_map[wid]
                    cprops = cnode.get("props") or {}
                    cw_n = _safe_float(cnode.get("w", 0.0))
                    ch_n = _safe_float(cnode.get("h", 0.0))
                    if cw_n > 0:
                        w["w"] = cw_n
                    if ch_n > 0:
                        w["h"] = ch_n
                    if wid in local_rects:
                        cb_origin = (local_rects[wid][0], local_rects[wid][1])
                        if not in_child_container or "pos" in w:
                            w["pos"] = [
                                round(local_rects[wid][0] - container_origin[0], 1),
                                round(local_rects[wid][1] - container_origin[1], 1),
                            ]
                            w.pop("same_line", None)
                    if "scroll" in cprops:
                        w["scroll"] = bool(cprops["scroll"])
                    if "border" in cprops:
                        w["border"] = bool(cprops["border"])
                    if not w_dyn:
                        if cprops.get("bg_color"):
                            w["bg_color"] = str(cprops["bg_color"])
                        if cprops.get("bg_alpha") is not None:
                            w["bg_alpha"] = _safe_float(cprops["bg_alpha"])
                        if cprops.get("border_color"):
                            w["border_color"] = str(cprops["border_color"])
                        if cprops.get("bg_texture"):
                            w["bg_texture"] = _resolve_asset_path(str(cprops["bg_texture"]))
                            if isinstance(cprops.get("bg_slice"), (list, tuple)) and len(cprops["bg_slice"]) == 4:
                                w["bg_slice"] = [_safe_float(v) for v in cprops["bg_slice"]]
                            if isinstance(cprops.get("bg_slice_px"), (list, tuple)) and len(cprops["bg_slice_px"]) == 4:
                                w["bg_slice_px"] = [_safe_float(v) for v in cprops["bg_slice_px"]]
                if isinstance(w.get("children"), list):
                    self._apply_widget_overrides(
                        w["children"],
                        child_map,
                        local_rects,
                        panel_origin,
                        in_child_container=True,
                        container_origin=cb_origin,
                        window_dynamic_style=w_dyn,
                    )
                continue
            lookup_id = wid
            if not lookup_id and not in_child_container and wtype in ("header_banner", "tabs", "button_row", "separator"):
                cand_id = f"{wtype}_{idx}"
                if cand_id in child_map:
                    lookup_id = cand_id
            if not lookup_id:
                continue
            node = child_map.get(lookup_id)
            lrect = local_rects.get(lookup_id)
            if node is None:
                rw = self._live_root_widgets.get(lookup_id) or self._root_widgets.get(lookup_id)
                if rw is not None:
                    node = rw[0]
                    ax, ay, aw, ah = rw[1]
                    lrect = (round(ax - panel_origin[0], 1), round(ay - panel_origin[1], 1), aw, ah)
            if node is None:
                continue
            nprops = node.get("props") or {}
            nw = _safe_float(lrect[2] if lrect is not None else (node.get("w", 0.0) or 0.0))
            nh = _safe_float(lrect[3] if lrect is not None else (node.get("h", 0.0) or 0.0))
            if (not in_child_container or "pos" in w) and lrect is not None:
                w["pos"] = [
                    round(lrect[0] - container_origin[0], 1),
                    round(lrect[1] - container_origin[1], 1),
                ]
                w.pop("same_line", None)
                if nw > 0 and wtype in ("text", "stat_row", "progress", "header_banner", "button_row", "tabs", "separator"):
                    w["w"] = nw
                if nh > 0 and wtype in ("text", "stat_row", "progress", "header_banner", "button_row", "tabs"):
                    w["h"] = nh

            if wtype in ("icon_slot", "image", "model3d", "minimap"):
                if nw > 0:
                    w["w"] = nw
                if nh > 0:
                    w["h"] = nh
                if wtype in ("icon_slot", "image"):
                    if nprops.get("fit"):
                        w["fit"] = str(nprops["fit"])
                    if nprops.get("focus_x") is not None:
                        w["focus_x"] = _safe_float(nprops["focus_x"])
                    if nprops.get("focus_y") is not None:
                        w["focus_y"] = _safe_float(nprops["focus_y"])
                if wtype == "icon_slot":
                    if nprops.get("frame_texture"):
                        w["frame_texture"] = _resolve_asset_path(str(nprops["frame_texture"]))
                    # 显式标记 dynamic_style=True 的控件（以及任意当前为空槽位的 icon_slot）保留运行时样式，不被设计器静态快照覆写
                    is_empty_slot = ("path" in w and not str(w.get("path") or "").strip())
                    if not (w_dyn or is_empty_slot):
                        if nprops.get("bg_texture"):
                            resolved_bg = _resolve_asset_path(str(nprops["bg_texture"]))
                            if _norm_path_key(resolved_bg) != _norm_path_key(str(w.get("bg_texture") or "")):
                                w["bg_texture"] = resolved_bg
                        if nprops.get("corner_text") and not w.get("charges"):
                            w["corner_text"] = str(nprops["corner_text"])
                        if nprops.get("border_color"):
                            w["border_color"] = str(nprops["border_color"])
                        if nprops.get("glow_border"):
                            w["glow_border"] = str(nprops["glow_border"])
                elif wtype == "image":
                    if nprops.get("alpha") is not None and not w_dyn:
                        w["alpha"] = max(0.0, min(1.0, _safe_float(nprops["alpha"])))
                    if isinstance(nprops.get("bg_slice"), (list, tuple)) and len(nprops["bg_slice"]) == 4:
                        w["bg_slice"] = [_safe_float(v) for v in nprops["bg_slice"]]
                    if isinstance(nprops.get("bg_slice_px"), (list, tuple)) and len(nprops["bg_slice_px"]) == 4:
                        w["bg_slice_px"] = [_safe_float(v) for v in nprops["bg_slice_px"]]
            elif wtype == "button":
                if nw > 0 and (not in_child_container or w.get("w")):
                    w["w"] = nw
                if nh > 0:
                    w["h"] = nh
                if nprops.get("text_color") and w.get("text_color") and not w_dyn:
                    w["text_color"] = str(nprops["text_color"])
            elif wtype == "text":
                if nprops.get("color") and not w_dyn:
                    w["color"] = str(nprops["color"])
                if nprops.get("font_size"):
                    fscale = round(max(0.4, min(6.0, _safe_float(nprops["font_size"], 17.0) / 17.0)), 2)
                    if abs(fscale - 1.0) > 0.01:
                        w["font_scale"] = fscale
                align = str(nprops.get("align") or "").strip().lower()
                valign = str(nprops.get("valign") or "").strip().lower()
                if align in ("left", "center", "right") and align != "left":
                    w["align"] = align
                    if nw > 0:
                        w["w"] = nw
                if valign in ("top", "center", "bottom") and valign != "top":
                    w["valign"] = valign
                    if nh > 0:
                        w["h"] = nh
            elif wtype == "stat_row":
                if nprops.get("left_color") and not w_dyn:
                    w["left_color"] = str(nprops["left_color"])
                if nprops.get("right_color") and not w_dyn:
                    w["right_color"] = str(nprops["right_color"])
                if nprops.get("left_font_size"):
                    lfs = _safe_float(nprops["left_font_size"], 17.0)
                    lscale = round(max(0.4, min(6.0, lfs / 17.0)), 2)
                    if abs(lscale - 1.0) > 0.01:
                        w["left_font_scale"] = lscale
                if nprops.get("right_font_size"):
                    rfs = _safe_float(nprops["right_font_size"], 17.0)
                    rscale = round(max(0.4, min(6.0, rfs / 17.0)), 2)
                    if abs(rscale - 1.0) > 0.01:
                        w["right_font_scale"] = rscale
            elif wtype == "separator":
                if nprops.get("color") and not w_dyn:
                    w["color"] = str(nprops["color"])
            elif wtype in ("progress", "header_banner", "button_row", "tabs"):
                if nh > 0:
                    w["h"] = nh
                if wtype == "header_banner" and nprops.get("accent") and not w_dyn:
                    w["accent"] = str(nprops["accent"])
                if wtype == "progress" and not w.get("fill_texture") and nprops.get("fill_texture"):
                    w["fill_texture"] = _resolve_asset_path(str(nprops["fill_texture"]))

    @staticmethod
    def _strip_dynamic_flags(widgets: List[Any]) -> None:
        for w in widgets:
            if isinstance(w, dict):
                w.pop("dynamic_style", None)
                ch = w.get("children")
                if isinstance(ch, list):
                    UILayoutBindingRegistry._strip_dynamic_flags(ch)

    @staticmethod
    def _raw_spec_signature(raw_spec: Any) -> str:
        try:
            payload = json.dumps(raw_spec, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError, OverflowError):
            payload = repr(raw_spec)
        return payload

    def apply_to_window(self, win_id: str, raw_spec: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(raw_spec, dict):
            raw_spec = {}
        with self._cache_lock:
            cache_key = (str(win_id), self._layout_version, self._raw_spec_signature(raw_spec))
            cached = self._apply_cache.get(cache_key)
            if cached is not None:
                self._cache_hits += 1
                return cached
            self._cache_misses += 1
            result = self._apply_to_window_uncached(str(win_id), raw_spec)
            if len(self._apply_cache) >= 256:
                self._apply_cache.pop(next(iter(self._apply_cache)))
            self._apply_cache[cache_key] = result
            return result

    def _apply_to_window_uncached(self, win_id: str, raw_spec: Dict[str, Any]) -> Dict[str, Any]:
        """将 `.ui.json` 面板与子控件布局覆写应用到窗口字典（不修改入参 raw_spec）。"""
        layout_key = str(raw_spec.get("layout_key") or win_id)
        binding = self.get_binding(layout_key)
        if binding is None:
            # 未绑定设计器布局的动态窗口（如悬浮 Tooltip）走轻量拷贝并剥离内部布局标记
            has_meta = (
                "layout_key" in raw_spec
                or "_layout_bottom_anchor" in raw_spec
                or "_layout_min_h" in raw_spec
                or "dynamic_style" in raw_spec
            )
            if has_meta or isinstance(raw_spec.get("widgets"), list):
                spec = _clone_window_spec(raw_spec)
                spec.pop("layout_key", None)
                spec.pop("_layout_bottom_anchor", None)
                spec.pop("_layout_min_h", None)
                spec.pop("dynamic_style", None)
                if isinstance(spec.get("widgets"), list):
                    self._strip_dynamic_flags(spec["widgets"])
                return spec
            return dict(raw_spec)

        spec = _clone_window_spec(raw_spec)
        spec.pop("layout_key", None)
        bottom_anchor = bool(spec.pop("_layout_bottom_anchor", False))
        min_h_mode = bool(spec.pop("_layout_min_h", False))
        win_dyn_style = bool(spec.pop("dynamic_style", False))

        lx, ly, lw, lh = binding.rect
        if bottom_anchor:
            cur_h = _safe_float(spec.get("h", lh), lh, 0.0)
            spec["x"] = lx
            spec["w"] = lw
            spec["y"] = round((ly + lh) - cur_h, 1)
        elif min_h_mode:
            cur_h = _safe_float(spec.get("h", lh), lh, 0.0)
            spec["x"] = lx
            spec["y"] = ly
            spec["w"] = lw
            spec["h"] = max(lh, cur_h)
        else:
            spec["x"] = lx
            spec["y"] = ly
            spec["w"] = lw
            spec["h"] = lh

        if not binding.visible:
            spec["visible"] = False

        p = binding.props
        # 显式 9 锚点透传给 C++ MapHudRect（props.screen_anchor 优先，其次非默认 top_left 的 .ui.json anchor，否则保留窗口自带 anchor）
        explicit_anc = str(p.get("screen_anchor") or "").strip().lower()
        if explicit_anc in _ANCHOR_FACTORS:
            spec["anchor"] = explicit_anc
        elif binding.anchor in _ANCHOR_FACTORS and binding.anchor != "top_left":
            spec["anchor"] = binding.anchor
        if "padding" in p and isinstance(p["padding"], (list, tuple)) and len(p["padding"]) >= 2:
            spec["padding"] = [_safe_float(p["padding"][0]), _safe_float(p["padding"][1])]
        if "bg_alpha" in p and p["bg_alpha"] is not None:
            spec["bg_alpha"] = _safe_float(p["bg_alpha"], 1.0)
        if "border_size" in p and p["border_size"] is not None:
            spec["border_size"] = _safe_float(p["border_size"])
        if p.get("border_color"):
            spec["border_color"] = str(p["border_color"])
        _is_transparent_win = bool(spec.get("no_background", False)) or _safe_float(spec.get("bg_alpha", 1.0), 1.0) <= 0.01
        if _is_transparent_win:
            spec.pop("accent_color", None)
        elif p.get("accent_color"):
            spec["accent_color"] = str(p["accent_color"])
        if "modal_dim" in p:
            # Layouts may add dimming, but cannot disable a caller-owned modal lock.
            if not bool(spec.get("modal_dim", False)):
                spec["modal_dim"] = bool(p["modal_dim"])
        if "no_inputs" in p:
            spec["no_inputs"] = bool(p["no_inputs"])
        if "no_titlebar" in p:
            spec["no_titlebar"] = bool(p["no_titlebar"])
        if p.get("anim"):
            spec["anim"] = str(p["anim"])

        # 背景贴图同步：若仍为已知 ui_skin_v2 贴图则自动保留/附带 9-slice 参数；若换了自定义图则切为新图
        raw_bg = str(p.get("bg_texture") or "").strip()
        if raw_bg:
            resolved_bg = _resolve_asset_path(raw_bg)
            cur_bg = str(spec.get("bg_texture") or "")
            if _norm_path_key(resolved_bg) != _norm_path_key(cur_bg):
                spec["bg_texture"] = resolved_bg
                fname = Path(resolved_bg.replace("\\", "/")).name.lower()
                skin_key = _SKIN_FILE_TO_KEY.get(fname)
                sk_props = skin_props(skin_key) if skin_key else {}
                if sk_props:
                    spec["bg_slice"] = list(sk_props["bg_slice"])
                    spec["bg_slice_px"] = list(sk_props["bg_slice_px"])
                else:
                    spec.pop("bg_slice", None)
                    spec.pop("bg_slice_px", None)
        elif "bg_texture" in p and not raw_bg and spec.get("bg_texture"):
            # 用户在设计器中主动清空背景图
            spec.pop("bg_texture", None)
            spec.pop("bg_slice", None)
            spec.pop("bg_slice_px", None)

        if isinstance(spec.get("widgets"), list):
            self._apply_widget_overrides(
                spec["widgets"],
                binding.children_by_id,
                binding.child_local_rects,
                (binding.rect[0], binding.rect[1]),
                window_dynamic_style=win_dyn_style,
            )

        return spec


ui_layout_binding = UILayoutBindingRegistry()


def install_live_preview_hooks() -> None:
    """幂等挂接 u16_layout_loader.apply_live_preview / remove_live_preview，
    使 15679 实时联调在命中现有真实面板时直接原地移动局内窗口，且不受小助手更新模板文件覆盖影响。
    """
    try:
        from ui import u16_layout_loader as _ll
        from ui.u14_imgui_bridge import imgui_overlay
    except Exception:
        return
    if getattr(_ll, "_w3_inplace_hooked", False):
        return
    orig_apply = _ll.apply_live_preview
    orig_remove = _ll.remove_live_preview

    def _wrapped_apply(layout_id: str, doc: Dict[str, Any], *, data: Optional[Dict[str, Any]] = None) -> int:
        if isinstance(doc, dict):
            panel_ids = [
                str(w.get("id") or "")
                for w in (doc.get("widgets") or [])
                if isinstance(w, dict) and w.get("type") == "panel" and w.get("id")
            ]
            if any(pid in imgui_overlay._raw_windows or ui_layout_binding.has_panel(pid) for pid in panel_ids):
                orig_remove(layout_id)
                bound_ids = ui_layout_binding.apply_live_doc(doc)
                imgui_overlay.reapply_layouts()
                imgui_overlay.flush()
                return len(bound_ids)
        return orig_apply(layout_id, doc, data=data)

    def _wrapped_remove(layout_id: str = "") -> int:
        removed = orig_remove(layout_id)
        cleared = ui_layout_binding.clear_live_overrides(layout_id)
        if cleared:
            imgui_overlay.reapply_layouts()
            imgui_overlay.flush()
        return removed + cleared

    _ll.apply_live_preview = _wrapped_apply  # type: ignore[assignment]
    _ll.remove_live_preview = _wrapped_remove  # type: ignore[assignment]
    setattr(_ll, "_w3_inplace_hooked", True)


install_live_preview_hooks()

__all__ = ["UILayoutBindingRegistry", "ui_layout_binding", "install_live_preview_hooks"]
