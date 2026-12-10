# -*- coding: utf-8 -*-
"""
ui/u16_layout_loader.py — 通用 .ui.json 布局运行时加载器 + 15679 局内实时预览引擎

用法示例（在 src/gameplay/ 中）：
    from ui import load_ui_layout

    hud = load_ui_layout("hud_top_bar", data={"wave": 1, "base_hp_ratio": 0.9})
    hud.on("qb:shop", lambda ev: open_shop())
    hud.set_data(wave=2, base_hp_ratio=0.75)

在 PY作图小助手 中开启「⚡ 局内实时联调」后，studio_bridge (15679) 会调用
apply_live_preview(layout_id, doc) 将设计器中的拖拽/改色/改字实时推送到魔兽客户端。
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from ui.u14_imgui_bridge import imgui_overlay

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

_TEMPLATE_RE = re.compile(r"\{\{\s*([a-zA-Z0-9_.-]+)\s*\}\}")
_SRC_ROOT = Path(__file__).resolve().parent.parent
_PROJECT_ROOT = _SRC_ROOT.parent if _SRC_ROOT.name.lower() == "src" else _SRC_ROOT


def _resolve_abs_rect(
    x: float,
    y: float,
    w: float,
    h: float,
    anchor: str = "top_left",
    parent_w: float = 1920.0,
    parent_h: float = 1080.0,
) -> Tuple[float, float, float, float]:
    fx, fy = _ANCHOR_FACTORS.get(anchor, (0.0, 0.0))
    ax = fx * (parent_w - w) + x
    ay = fy * (parent_h - h) + y
    return (round(ax, 1), round(ay, 1), max(4.0, round(w, 1)), max(4.0, round(h, 1)))


def _render_tpl(text: str, data: Dict[str, Any]) -> str:
    if not text or "{{" not in text or not data:
        return text
    return _TEMPLATE_RE.sub(lambda m: str(data[m.group(1)]) if m.group(1) in data else m.group(0), text)


def _resolve_asset(raw_path: str) -> str:
    p = str(raw_path or "").strip()
    if not p:
        return p
    env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
    roots: List[Path] = []
    if env_assets:
        roots.append(Path(env_assets))
    roots.extend([_PROJECT_ROOT / "assets", _SRC_ROOT / "assets", _PROJECT_ROOT])

    low = p.lower()
    if low.startswith(("replaceabletextures\\", "replaceabletextures/", "ui\\", "textures\\")):
        for r in roots[:2]:
            cand = r / p.replace("\\", "/")
            if cand.is_file():
                return str(cand)
        return p
    cp = Path(p)
    if cp.is_absolute():
        return str(cp)
    for r in roots:
        cand = r / p.replace("\\", "/")
        if cand.is_file():
            return str(cand)
    return p


def _compile_leaf(node: Dict[str, Any], data: Dict[str, Any], *, same_line: bool = False) -> Dict[str, Any]:
    wtype = str(node.get("type") or "text")
    wid = str(node.get("id") or wtype)
    props = node.get("props") or {}
    bind_key = str(node.get("bind_key") or "").strip()
    act_mode = str(node.get("action_mode") or ("callback" if node.get("action") else "none"))
    raw_act = _render_tpl(str(node.get("action") or ""), data)
    action = "" if act_mode == "none" else (raw_act or (f"ui:close:{wid}" if act_mode == "close_self" else f"ui:{wid}"))
    tooltip = _render_tpl(str(node.get("tooltip") or ""), data)
    w = float(node.get("w", 100))
    h = float(node.get("h", 28))

    out: Dict[str, Any] = {"type": wtype, "id": wid}
    if same_line:
        out["same_line"] = True

    if wtype == "text":
        out["text"] = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("text", "")), data)
        out["color"] = str(props.get("color") or "#F2EAD9")
        out["wrap"] = bool(props.get("wrap", True))
    elif wtype == "button":
        out["label"] = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("label", "按钮")), data)
        out["action"] = action or f"ui:{wid}"
        out["w"] = w
        out["h"] = h
        if props.get("color"):
            out["color"] = str(props["color"])
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "progress":
        val = props.get("value", 0.5)
        if bind_key and bind_key in data:
            try:
                val = float(data[bind_key])
            except (TypeError, ValueError):
                pass
        out["value"] = max(0.0, min(1.0, float(val)))
        out["overlay"] = _render_tpl(str(props.get("overlay", "")), data)
        out["color"] = str(props.get("color") or "#28AA55")
        if props.get("trail_color"):
            out["trail_color"] = str(props["trail_color"])
        out["h"] = h
    elif wtype == "icon_slot":
        raw_icon = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset(raw_icon)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("corner_text"):
            out["corner_text"] = _render_tpl(str(props["corner_text"]), data)
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "image":
        raw_img = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["type"] = "icon_slot"
        out["path"] = _resolve_asset(raw_img)
        out["w"] = w
        out["h"] = h
        out["border_color"] = str(props.get("border_color") or "#00000000")
        if action and str(node.get("action_mode") or "none") != "none":
            out["action"] = action
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "model3d":
        raw_mdl = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset(raw_mdl)
        if props.get("portrait_path"):
            out["portrait_path"] = _resolve_asset(str(props["portrait_path"]))
        if props.get("fallback_icon"):
            out["fallback_icon"] = _resolve_asset(str(props["fallback_icon"]))
        out["team_color"] = int(props.get("team_color", 0) or 0)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "stat_row":
        out["left"] = _render_tpl(str(props.get("left", "")), data)
        out["left_color"] = str(props.get("left_color") or "#FFCC44")
        out["right"] = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("right", "")), data)
        out["right_color"] = str(props.get("right_color") or "#E6ECF5")
    elif wtype == "header_banner":
        out["left"] = _render_tpl(str(props.get("left", "")), data)
        out["right"] = _render_tpl(str(props.get("right", "")), data)
        out["accent"] = str(props.get("accent") or "#D9A844")
        out["h"] = h
    elif wtype == "separator":
        if props.get("color"):
            out["color"] = str(props["color"])
    elif wtype == "sparkline":
        vals = props.get("values") or [0.0, 0.0]
        if bind_key and isinstance(data.get(bind_key), (list, tuple)):
            vals = [float(v) for v in data[bind_key]]
        out["values"] = [float(v) for v in vals] if vals else [0.0, 0.0]
        out["color"] = str(props.get("color") or "#66EE99")
        out["overlay"] = _render_tpl(str(props.get("overlay", "")), data)
        out["h"] = h
    elif wtype == "button_row":
        raw_btns = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("buttons") or [])
        c_btns = []
        for idx, b in enumerate(raw_btns):
            if not isinstance(b, dict):
                continue
            cb = {
                "id": str(b.get("id") or f"{wid}_b{idx}"),
                "label": _render_tpl(str(b.get("label") or f"按钮{idx + 1}"), data),
                "action": _render_tpl(str(b.get("action") or f"{wid}:b{idx}"), data),
            }
            if b.get("color"):
                cb["color"] = str(b["color"])
            if b.get("tooltip"):
                cb["tooltip"] = _render_tpl(str(b["tooltip"]), data)
            c_btns.append(cb)
        out["h"] = h
        out["buttons"] = c_btns
    elif wtype == "tabs":
        raw_items = props.get("items") or []
        active_idx = int(data[bind_key]) if (bind_key and bind_key in data and isinstance(data[bind_key], int)) else int(props.get("active_index", 0) or 0)
        c_tabs = []
        for idx, it in enumerate(raw_items):
            if not isinstance(it, dict):
                continue
            c_tabs.append({
                "id": str(it.get("id") or f"{wid}_t{idx}"),
                "label": _render_tpl(str(it.get("label") or f"页签{idx + 1}"), data),
                "active": idx == active_idx,
                "action": _render_tpl(str(it.get("action") or f"{wid}:tab:{idx}"), data),
                "w": float(it.get("w", 110) or 110),
            })
        out["h"] = h
        out["items"] = c_tabs
    elif wtype == "grid":
        raw_cards = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("cards") or [])
        card_h = float(props.get("card_h", 116) or 116)
        c_cards = []
        for idx, c in enumerate(raw_cards):
            if not isinstance(c, dict):
                continue
            cc = {
                "id": str(c.get("id") or f"{wid}_c{idx}"),
                "title": _render_tpl(str(c.get("title") or ""), data),
                "subtitle": _render_tpl(str(c.get("subtitle") or ""), data),
                "desc": _render_tpl(str(c.get("desc") or ""), data),
                "btn_label": _render_tpl(str(c.get("btn_label") or "选择"), data),
                "action": _render_tpl(str(c.get("action") or f"{wid}:pick:{idx}"), data),
                "accent_color": str(c.get("accent_color") or "#D9A844"),
                "h": float(c.get("h", card_h) or card_h),
            }
            if c.get("selected"):
                cc["selected"] = True
            if c.get("tooltip"):
                cc["tooltip"] = _render_tpl(str(c["tooltip"]), data)
            c_cards.append(cc)
        out["cols"] = max(1, int(props.get("cols", 3) or 3))
        out["cards"] = c_cards
    elif wtype == "minimap":
        raw_mm = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", "war3mapMap.blp"))
        out["path"] = _resolve_asset(raw_mm)
        out["w"] = w
        out["h"] = h
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if action:
            out["action"] = action
    return out


def compile_layout_windows(
    doc: Dict[str, Any],
    data: Optional[Dict[str, Any]] = None,
    *,
    win_prefix: str = "",
) -> List[Tuple[str, Dict[str, Any]]]:
    """将 .ui.json 文档编译为 (win_id, win_spec) 列表，直接提交给 imgui_overlay。"""
    if not isinstance(doc, dict):
        return []
    merged: Dict[str, Any] = {}
    if isinstance(doc.get("preview_data"), dict):
        merged.update(doc["preview_data"])
    if isinstance(data, dict):
        merged.update(data)

    canvas = doc.get("canvas") if isinstance(doc.get("canvas"), dict) else {}
    cw = float(canvas.get("width", 1920) or 1920)
    ch = float(canvas.get("height", 1080) or 1080)
    layout_id = str(doc.get("id") or "custom_ui")
    prefix = win_prefix or f"uil_{layout_id}"

    raw_widgets = doc.get("widgets") if isinstance(doc.get("widgets"), list) else []
    widgets = [w for w in raw_widgets if isinstance(w, dict)]

    def _vis(node: Dict[str, Any]) -> bool:
        if not node.get("visible", True):
            return False
        vk = str(node.get("visible_key") or "").strip()
        if vk and vk in merged:
            return bool(merged[vk])
        return True

    panel_rects: Dict[str, Tuple[float, float, float, float]] = {}
    panel_nodes: Dict[str, Dict[str, Any]] = {}
    kids_map: Dict[str, List[Dict[str, Any]]] = {}
    top_leaves: List[Dict[str, Any]] = []

    for n in widgets:
        if n.get("type") == "panel":
            pid = str(n.get("id") or "panel")
            panel_nodes[pid] = n
            kids_map.setdefault(pid, [])
            panel_rects[pid] = _resolve_abs_rect(
                float(n.get("x", 0)), float(n.get("y", 0)),
                float(n.get("w", 400)), float(n.get("h", 240)),
                str(n.get("anchor") or "top_left"), cw, ch,
            )

    for n in widgets:
        if n.get("type") == "panel":
            continue
        pid = str(n.get("parent") or "")
        if pid and pid in panel_nodes:
            kids_map[pid].append(n)
        else:
            top_leaves.append(n)

    windows: List[Tuple[str, Dict[str, Any]]] = []

    def _micro_win(wid: str, node: Dict[str, Any], ax: float, ay: float, w: float, h: float, *, force_no_inputs: bool = False) -> Tuple[str, Dict[str, Any]]:
        wtype = str(node.get("type") or "text")
        amode = str(node.get("action_mode") or "callback")
        interactive = wtype in ("button", "icon_slot", "model3d", "image", "button_row", "tabs", "grid", "minimap") and amode != "none" and bool(
            node.get("action") or amode == "close_self" or wtype in ("button", "button_row", "tabs", "grid", "minimap")
        )
        if wtype == "image" and not interactive:
            props = node.get("props") or {}
            bk = str(node.get("bind_key") or "").strip()
            raw_img = str(merged[bk]) if (bk and bk in merged) else str(props.get("path", ""))
            bcol = str(props.get("border_color") or "").strip()
            has_border = bool(bcol and bcol.upper() != "#00000000")
            spec_img: Dict[str, Any] = {
                "title": str(node.get("name") or node.get("id") or "image"),
                "x": round(ax, 1),
                "y": round(ay, 1),
                "w": max(8.0, round(w, 1)),
                "h": max(8.0, round(h, 1)),
                "no_titlebar": True,
                "no_scrollbar": True,
                "no_inputs": True,
                "border_size": 1.0 if has_border else 0.0,
                "padding": [0, 0],
                "bg_alpha": max(0.0, min(1.0, float(props.get("alpha", 1.0)))),
                "bg_texture": _resolve_asset(raw_img),
                "visible": True,
                "widgets": [],
            }
            if has_border:
                spec_img["border_color"] = bcol
            return (wid, spec_img)
        spec: Dict[str, Any] = {
            "title": str(node.get("name") or node.get("id") or wtype),
            "x": round(ax, 1),
            "y": round(ay, 1),
            "w": max(16.0, round(w + 4.0, 1)),
            "h": max(16.0, round(h + 4.0, 1)),
            "no_titlebar": True,
            "no_scrollbar": True,
            "no_inputs": True if force_no_inputs else (not interactive),
            "border_size": 0.0,
            "padding": [2, 2],
            "bg_alpha": 0.0,
            "visible": True,
            "widgets": [_compile_leaf(node, merged)],
        }
        return (wid, spec)

    # 按顶层条目顺序严格分组输出（面板 + 紧随其后的自身子控件），杜绝下层面板子控件穿透上层面板
    for n in widgets:
        if n.get("parent") and str(n["parent"]) in panel_nodes:
            continue
        if not _vis(n):
            continue

        if n.get("type") != "panel":
            ax, ay, w, h = _resolve_abs_rect(
                float(n.get("x", 0)), float(n.get("y", 0)),
                float(n.get("w", 100)), float(n.get("h", 28)),
                str(n.get("anchor") or "top_left"), cw, ch,
            )
            windows.append(_micro_win(f"{prefix}__{n.get('id', 'w')}", n, ax, ay, w, h))
            continue

        pid = str(n.get("id") or "panel")
        px, py, pw, ph = panel_rects[pid]
        props = n.get("props") or {}
        mode = str(props.get("layout_mode") or "free")
        no_inputs = bool(props.get("no_inputs", False))

        spec: Dict[str, Any] = {
            "title": _render_tpl(str(props.get("title") or n.get("name") or pid), merged),
            "x": px, "y": py, "w": pw, "h": ph,
            "no_titlebar": bool(props.get("no_titlebar", True)),
            "no_scrollbar": bool(props.get("no_scrollbar", True)),
            "no_inputs": no_inputs,
            "modal_dim": bool(props.get("modal_dim", False)),
            "bg_alpha": float(props.get("bg_alpha", 0.90)),
            "border_size": float(props.get("border_size", 1.0)),
            "padding": list(props.get("padding") or [10, 8]),
            "visible": True,
            "widgets": [],
        }
        for opt_k in ("border_color", "accent_color", "glow_border", "anim"):
            val_opt = str(props.get(opt_k) or "").strip()
            if val_opt and val_opt.upper() != "#00000000":
                spec[opt_k] = val_opt
        if float(props.get("pulse_speed", 0.0) or 0.0) > 0:
            spec["pulse_speed"] = float(props["pulse_speed"])
        if props.get("bg_texture"):
            spec["bg_texture"] = _resolve_asset(str(props["bg_texture"]))

        kids = [c for c in kids_map.get(pid, []) if _vis(c)]
        if mode == "flow":
            ordered = []
            for c in kids:
                cx, cy, _cw, _ch = _resolve_abs_rect(
                    float(c.get("x", 0)), float(c.get("y", 0)),
                    float(c.get("w", 100)), float(c.get("h", 28)),
                    str(c.get("anchor") or "top_left"), pw, ph,
                )
                ordered.append((cy, cx, c))
            ordered.sort(key=lambda t: (round(t[0] / 8.0), t[1]))
            prev_y: Optional[float] = None
            for cy, _cx, c in ordered:
                same_line = prev_y is not None and abs(cy - prev_y) <= 10.0
                spec["widgets"].append(_compile_leaf(c, merged, same_line=same_line))
                prev_y = cy
            windows.append((f"{prefix}__{pid}", spec))
        else:
            windows.append((f"{prefix}__{pid}", spec))
            for c in kids:
                cx, cy, cw_c, ch_c = _resolve_abs_rect(
                    float(c.get("x", 0)), float(c.get("y", 0)),
                    float(c.get("w", 100)), float(c.get("h", 28)),
                    str(c.get("anchor") or "top_left"), pw, ph,
                )
                windows.append(
                    _micro_win(f"{prefix}__{pid}__{c.get('id', 'w')}", c, px + cx, py + cy, cw_c, ch_c, force_no_inputs=no_inputs)
                )

    return windows


def _resolve_layout_file(name_or_path: str | Path) -> Path:
    p = Path(name_or_path)
    if p.is_file():
        return p
    raw = str(name_or_path).strip()
    if not raw.endswith(".ui.json"):
        raw = f"{raw}.ui.json"
    for base in (_SRC_ROOT / "ui_layouts", _PROJECT_ROOT / "src" / "ui_layouts", _PROJECT_ROOT / "ui_layouts"):
        cand = base / raw
        if cand.is_file():
            return cand
    return _SRC_ROOT / "ui_layouts" / raw


class ImGuiLayoutView:
    """将单个 .ui.json 文件挂载为可响应事件、支持实时数据更新与热预览的 ImGui 视图。"""

    def __init__(
        self,
        doc: Dict[str, Any],
        *,
        source_path: Optional[Path] = None,
        data: Optional[Dict[str, Any]] = None,
        visible: bool = True,
        win_prefix: str = "",
    ) -> None:
        self._doc: Dict[str, Any] = dict(doc)
        self.layout_id: str = str(self._doc.get("id") or "custom_ui")
        self._source_path = source_path
        self._data: Dict[str, Any] = dict(data) if isinstance(data, dict) else {}
        self._visible: bool = bool(visible)
        self._win_prefix: str = win_prefix or f"uil_{self.layout_id}"
        self._active_win_ids: Set[str] = set()
        self._action_handlers: Dict[str, List[Callable[[str], None]]] = {}
        self._destroyed: bool = False

        imgui_overlay.on_action("", self._dispatch_action)
        _ACTIVE_VIEWS[self.layout_id] = self
        if self._visible:
            self.sync()

    def _find_action_nodes(self, ev: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for w in self._doc.get("widgets", []):
            if not isinstance(w, dict):
                continue
            wid = str(w.get("id") or w.get("type") or "")
            raw_act = _render_tpl(str(w.get("action") or ""), self._data)
            amode = str(w.get("action_mode") or ("callback" if raw_act else "none"))
            if amode == "none":
                continue
            expected = raw_act or (f"ui:close:{wid}" if amode == "close_self" else f"ui:{wid}")
            if expected == ev:
                out.append(w)
        return out

    def _dispatch_action(self, ev: str) -> None:
        if self._destroyed or not self._visible:
            return
        # 先执行 .ui.json 声明的内置高可用动作模式（close_self / toggle_panel / sync）
        for w in self._find_action_nodes(ev):
            amode = str(w.get("action_mode") or "callback")
            if amode == "close_self":
                self.hide()
                break
            if amode == "toggle_panel":
                target_pid = str(w.get("action") or "")
                for pw in self._doc.get("widgets", []):
                    if isinstance(pw, dict) and pw.get("id") == target_pid:
                        pw["visible"] = not bool(pw.get("visible", True))
                        self.sync()
                        break
            elif amode == "sync":
                try:
                    from ui.u11_sync_bridge import ui_sync

                    raw_p = str(w.get("action_payload") or "").strip()
                    payload: Dict[str, Any] = {}
                    if raw_p:
                        parsed = json.loads(_render_tpl(raw_p, self._data))
                        if isinstance(parsed, dict):
                            payload = parsed
                    ui_sync.emit_click(ev, payload)
                except Exception:
                    pass
        exact = self._action_handlers.get(ev)
        if exact:
            for fn in list(exact):
                try:
                    fn(ev)
                except Exception:
                    pass
        wild = self._action_handlers.get("*")
        if wild:
            for fn in list(wild):
                try:
                    fn(ev)
                except Exception:
                    pass

    def on(self, action: str, handler: Callable[[str], None]) -> "ImGuiLayoutView":
        """注册指定 action 字符串（或 '*' 通配）的点击回调。"""
        self._action_handlers.setdefault(str(action), []).append(handler)
        return self

    def set_data(self, **kwargs: Any) -> "ImGuiLayoutView":
        changed = False
        for k, v in kwargs.items():
            if k not in self._data or self._data[k] != v:
                self._data[k] = v
                changed = True
        if changed and self._visible:
            self.sync()
        return self

    def update(self, data: Dict[str, Any]) -> "ImGuiLayoutView":
        if isinstance(data, dict):
            changed = False
            for k, v in data.items():
                if k not in self._data or self._data[k] != v:
                    self._data[k] = v
                    changed = True
            if changed and self._visible:
                self.sync()
        return self

    def replace_doc(self, doc: Dict[str, Any]) -> None:
        self._doc = dict(doc)
        if self._visible:
            self.sync()

    def reload_from_disk(self) -> bool:
        if self._source_path is None or not self._source_path.is_file():
            return False
        try:
            self._doc = json.loads(self._source_path.read_text(encoding="utf-8"))
            if self._visible:
                self.sync()
            return True
        except Exception:
            return False

    def show(self) -> None:
        self._visible = True
        self.sync()

    def hide(self) -> None:
        self._visible = False
        self._clear_windows()

    def _clear_windows(self) -> None:
        for wid in list(self._active_win_ids):
            imgui_overlay.remove_window(wid)
        self._active_win_ids.clear()

    def sync(self) -> int:
        if self._destroyed or not self._visible:
            self._clear_windows()
            return 0
        compiled = compile_layout_windows(self._doc, self._data, win_prefix=self._win_prefix)
        new_ids: Set[str] = set()
        for wid, spec in compiled:
            imgui_overlay.set_window(wid, spec)
            new_ids.add(wid)
        for stale in list(self._active_win_ids - new_ids):
            imgui_overlay.remove_window(stale)
        self._active_win_ids = new_ids
        return len(new_ids)

    def destroy(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        imgui_overlay.off_action(self._dispatch_action)
        self._clear_windows()
        if _ACTIVE_VIEWS.get(self.layout_id) is self:
            _ACTIVE_VIEWS.pop(self.layout_id, None)


_ACTIVE_VIEWS: Dict[str, ImGuiLayoutView] = {}
_LIVE_PREVIEW_WINS: Dict[str, Set[str]] = {}
_LIVE_ECHO_CALLBACK: Optional[Callable[[str], None]] = None
_LIVE_ECHO_HOOKED: bool = False


def set_live_event_echo(callback: Optional[Callable[[str], None]]) -> None:
    """注册 15679 双向联调事件回显钩子：局内点击任意 ImGui 控件时通知 Studio 高亮对应控件。"""
    global _LIVE_ECHO_CALLBACK, _LIVE_ECHO_HOOKED
    _LIVE_ECHO_CALLBACK = callback
    if callback is not None and not _LIVE_ECHO_HOOKED:
        _LIVE_ECHO_HOOKED = True

        def _on_any_ev(ev: str) -> None:
            if _LIVE_ECHO_CALLBACK is not None and (_LIVE_PREVIEW_WINS or _ACTIVE_VIEWS):
                try:
                    _LIVE_ECHO_CALLBACK(ev)
                except Exception:
                    pass

        imgui_overlay.on_action("", _on_any_ev)


def load_ui_layout(
    name_or_path: str | Path,
    *,
    data: Optional[Dict[str, Any]] = None,
    visible: bool = True,
) -> ImGuiLayoutView:
    """从 src/ui_layouts/<name>.ui.json 加载并返回一个 ImGuiLayoutView 实例。"""
    p = _resolve_layout_file(name_or_path)
    doc = json.loads(p.read_text(encoding="utf-8"))
    return ImGuiLayoutView(doc, source_path=p, data=data, visible=visible)


def apply_live_preview(
    layout_id: str,
    doc: Dict[str, Any],
    *,
    data: Optional[Dict[str, Any]] = None,
) -> int:
    """
    供 15679 studio_bridge 调用：将 PY作图小助手 正在编辑的布局即时推送到魔兽局内 ImGui。
    - 若局内已有同 layout_id 的存活 ImGuiLayoutView，直接原地热替换其布局（保留实时业务数据）。
    - 否则作为独立实时预览层渲染，自动清理旧控件窗口并立刻 flush。
    """
    lid = str(layout_id or doc.get("id") or "live_preview")
    existing = _ACTIVE_VIEWS.get(lid)
    if existing is not None and not existing._destroyed:
        existing._doc = dict(doc)
        if isinstance(data, dict) and data:
            existing._data.update(data)
        existing._visible = True
        n = existing.sync()
        imgui_overlay.flush()
        return n

    prefix = f"uil_live_{lid}"
    compiled = compile_layout_windows(doc, data, win_prefix=prefix)
    prev_ids = _LIVE_PREVIEW_WINS.get(lid, set())
    new_ids: Set[str] = set()
    for wid, spec in compiled:
        imgui_overlay.set_window(wid, spec)
        new_ids.add(wid)
    for stale in list(prev_ids - new_ids):
        imgui_overlay.remove_window(stale)
    _LIVE_PREVIEW_WINS[lid] = new_ids
    imgui_overlay.flush()
    return len(new_ids)


def remove_live_preview(layout_id: str = "") -> int:
    """清除指定（或全部）15679 实时预览窗口。"""
    removed = 0
    targets = [str(layout_id)] if layout_id else list(_LIVE_PREVIEW_WINS.keys())
    for lid in targets:
        ids = _LIVE_PREVIEW_WINS.pop(lid, set())
        for wid in ids:
            imgui_overlay.remove_window(wid)
            removed += 1
    if removed:
        imgui_overlay.flush()
    return removed


def _resolve_layouts_dir(layouts_dir: Optional[str | Path] = None) -> Path:
    if layouts_dir is not None:
        return Path(layouts_dir)
    for cand in (_SRC_ROOT / "ui_layouts", _PROJECT_ROOT / "src" / "ui_layouts", _PROJECT_ROOT / "ui_layouts"):
        if cand.is_dir():
            return cand
    return _SRC_ROOT / "ui_layouts"


class UILayoutSuite:
    """
    整套 UI 自动管理器（扫描加载 src/ui_layouts/*.ui.json + 开发期自动磁盘热重载）。

    无论通过小助手 15679 实时联调、Ctrl+S 保存，还是 AI 直接修改磁盘上的 .ui.json，
    局内正在运行的界面都会自动热刷新，同时完整保留实时业务数据与点击回调。
    """

    def __init__(
        self,
        *,
        layouts_dir: Optional[str | Path] = None,
        auto_show: Tuple[str, ...] = (),
        auto_watch: bool = True,
        watch_ms: int = 500,
    ) -> None:
        self._dir: Path = _resolve_layouts_dir(layouts_dir)
        self._auto_show: Set[str] = set(auto_show)
        self._views: Dict[str, ImGuiLayoutView] = {}
        self._file_mtimes: Dict[Path, int] = {}
        self._file_to_id: Dict[Path, str] = {}
        self._watch_timer: Any = None
        self._destroyed: bool = False

        self.poll_disk_changes(initial=True)

        # 发布版或显式关闭监听时不启定时器，零性能损耗
        is_release = bool(os.environ.get("WAR3PY_RELEASE", "").strip())
        if auto_watch and not is_release:
            try:
                from core.m05_timer import timer_loop

                self._watch_timer = timer_loop(max(250, int(watch_ms)), lambda _t=None: self.poll_disk_changes())
            except Exception:
                self._watch_timer = None

    @property
    def layout_ids(self) -> List[str]:
        return sorted(self._views.keys())

    def __getitem__(self, layout_id: str) -> ImGuiLayoutView:
        return self._views[layout_id]

    def get(self, layout_id: str) -> Optional[ImGuiLayoutView]:
        return self._views.get(layout_id)

    def show(self, layout_id: str, **data: Any) -> Optional[ImGuiLayoutView]:
        v = self._views.get(layout_id)
        if v is not None:
            if data:
                v.set_data(**data)
            v.show()
        return v

    def hide(self, layout_id: str) -> None:
        v = self._views.get(layout_id)
        if v is not None:
            v.hide()

    def set_data(self, layout_id: str, **data: Any) -> None:
        v = self._views.get(layout_id)
        if v is not None:
            v.set_data(**data)

    def on(self, layout_id: str, action: str, handler: Callable[[str], None]) -> "UILayoutSuite":
        v = self._views.get(layout_id)
        if v is not None:
            v.on(action, handler)
        return self

    def poll_disk_changes(self, *, initial: bool = False) -> int:
        """扫描 src/ui_layouts/*.ui.json，自动加载新文件、热重载变更文件并清理已删文件。返回本次更新数量。"""
        if self._destroyed or not self._dir.is_dir():
            return 0
        updated = 0
        cur_files: Set[Path] = set()
        for p in sorted(self._dir.glob("*.ui.json")):
            cur_files.add(p)
            try:
                mt = p.stat().st_mtime_ns
            except OSError:
                continue
            prev_mt = self._file_mtimes.get(p)
            if prev_mt is None:
                try:
                    doc = json.loads(p.read_text(encoding="utf-8"))
                    lid = str(doc.get("id") or (p.name[:-8] if p.name.endswith(".ui.json") else p.stem))
                    view = ImGuiLayoutView(doc, source_path=p, visible=(lid in self._auto_show))
                    self._views[lid] = view
                    self._file_mtimes[p] = mt
                    self._file_to_id[p] = lid
                    updated += 1
                except Exception:
                    continue
            elif mt != prev_mt:
                lid = self._file_to_id.get(p, "")
                view = self._views.get(lid)
                if view is not None and view.reload_from_disk():
                    self._file_mtimes[p] = mt
                    updated += 1

        # 清理磁盘上已被删除的布局文件
        for stale_p in list(self._file_mtimes.keys()):
            if stale_p not in cur_files:
                self._file_mtimes.pop(stale_p, None)
                lid = self._file_to_id.pop(stale_p, "")
                v = self._views.pop(lid, None)
                if v is not None:
                    v.destroy()
                    updated += 1

        if updated and not initial:
            imgui_overlay.flush()
        return updated

    def destroy_all(self) -> None:
        if self._destroyed:
            return
        self._destroyed = True
        if self._watch_timer is not None:
            try:
                self._watch_timer.remove()
            except Exception:
                pass
            self._watch_timer = None
        for v in list(self._views.values()):
            v.destroy()
        self._views.clear()
        self._file_mtimes.clear()
        self._file_to_id.clear()


def load_all_ui_layouts(
    *,
    layouts_dir: Optional[str | Path] = None,
    auto_show: Tuple[str, ...] = (),
    auto_watch: bool = True,
    watch_ms: int = 500,
) -> UILayoutSuite:
    """一键扫描加载项目 src/ui_layouts/ 下全部 .ui.json，并默认开启开发期实时磁盘热更新。"""
    return UILayoutSuite(layouts_dir=layouts_dir, auto_show=auto_show, auto_watch=auto_watch, watch_ms=watch_ms)


__all__ = [
    "ImGuiLayoutView",
    "UILayoutSuite",
    "apply_live_preview",
    "compile_layout_windows",
    "load_all_ui_layouts",
    "load_ui_layout",
    "remove_live_preview",
    "set_live_event_echo",
]
