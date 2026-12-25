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

_LOADER_TEMPLATE_VERSION = 8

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


_CONTAINER_TYPES: Tuple[str, ...] = ("panel", "clip_box")


def _norm_slice_field(val: Any) -> List[float]:
    if val is None or val == "" or val is False:
        return []
    if isinstance(val, (int, float)):
        v = max(0.0, float(val))
        return [v, v, v, v] if v > 0 else []
    if isinstance(val, str):
        parts = [p.strip() for p in val.replace("，", ",").split(",") if p.strip()]
        try:
            val = [max(0.0, float(p)) for p in parts]
        except ValueError:
            return []
    if isinstance(val, (list, tuple)):
        try:
            nums = [max(0.0, float(x)) for x in val]
        except (TypeError, ValueError):
            return []
        if len(nums) == 1 and nums[0] > 0:
            return [nums[0], nums[0], nums[0], nums[0]]
        if len(nums) == 2 and any(x > 0 for x in nums):
            return [nums[0], nums[1], nums[0], nums[1]]
        if len(nums) >= 4 and any(x > 0 for x in nums[:4]):
            return [nums[0], nums[1], nums[2], nums[3]]
    return []


def _attach_slice_and_uv(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
    uv = src.get("bg_uv")
    if isinstance(uv, (list, tuple)) and len(uv) == 4:
        dst["bg_uv"] = [float(v) for v in uv]
    s_rel = _norm_slice_field(src.get("bg_slice"))
    if s_rel:
        dst["bg_slice"] = s_rel
    s_px = _norm_slice_field(src.get("bg_slice_px"))
    if s_px:
        dst["bg_slice_px"] = s_px


def _strip_asset_prefix(norm_path: str) -> List[str]:
    """生成剥离 src/assets/ 与 assets/ 前缀后的候选相对路径，兼容发布包 WAR3PY_ASSETS_DIR。"""
    cands: List[str] = []
    low = norm_path.lower()
    if low.startswith("src/assets/"):
        cands.append(norm_path[11:])
    elif low.startswith("assets/"):
        cands.append(norm_path[7:])
    if norm_path not in cands:
        cands.append(norm_path)
    return cands


def _resolve_asset(raw_path: str) -> str:
    p = str(raw_path or "").strip()
    if not p:
        return p
    norm_p = p.replace("\\", "/").lstrip("./")
    env_assets = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
    cp = Path(p)
    if cp.is_absolute():
        return str(cp)

    stripped_cands = _strip_asset_prefix(norm_p)

    # 1. 发布版优先查 WAR3PY_ASSETS_DIR（先剥离 src/assets/ 与 assets/ 前缀再拼接）
    if env_assets:
        env_root = Path(env_assets)
        for rel in stripped_cands:
            cand = env_root / rel
            if cand.is_file():
                return str(cand)

    low = norm_p.lower()
    dev_roots = [_PROJECT_ROOT / "assets", _SRC_ROOT / "assets", _PROJECT_ROOT, _SRC_ROOT]
    if low.startswith(("replaceabletextures/", "ui/", "textures/")):
        for r in dev_roots[:2]:
            cand = r / norm_p
            if cand.is_file():
                return str(cand)
        return p

    for r in dev_roots:
        for rel in (norm_p, *stripped_cands):
            cand = r / rel
            if cand.is_file():
                return str(cand)
    return p


def _estimate_text_size(txt: str, font_size: float, max_w: float, wrap: bool) -> Tuple[float, float]:
    fs = max(8.0, float(font_size or 17.0))
    line_h = fs * 1.25
    raw_lines = str(txt or "").rstrip("\r\n").split("\n") or [""]
    avail_w = max(fs, float(max_w) - 4.0) if (wrap and max_w > 8.0) else 1e9
    total_lines = 0
    widest = 0.0
    for ln in raw_lines:
        cur_w = 0.0
        for ch in ln:
            cw_ch = fs * 0.96 if ord(ch) > 127 else (fs * 0.35 if ch == " " else fs * 0.54)
            if wrap and cur_w > 0.0 and (cur_w + cw_ch) > avail_w:
                widest = max(widest, cur_w)
                total_lines += 1
                cur_w = cw_ch
            else:
                cur_w += cw_ch
        widest = max(widest, cur_w)
        total_lines += 1
    est_w = min(float(max_w), widest) if max_w > 0.0 else widest
    est_h = max(1, total_lines) * line_h
    return (round(est_w, 1), round(est_h, 1))


def _compile_leaf(
    node: Dict[str, Any],
    data: Dict[str, Any],
    *,
    same_line: bool = False,
    pos: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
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
    if pos is not None:
        out["pos"] = [round(float(pos[0]), 1), round(float(pos[1]), 1)]
    elif same_line:
        out["same_line"] = True

    if wtype == "text":
        txt = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("text", "")), data)
        align = str(props.get("align") or "left").lower()
        if align not in ("left", "center", "right"):
            align = "left"
        valign = str(props.get("valign") or "top").lower()
        if valign not in ("top", "center", "bottom"):
            valign = "top"
        wrap_on = bool(props.get("wrap", True))
        fsize = float(props.get("font_size", 17) or 17)
        out["text"] = txt
        out["color"] = str(props.get("color") or "#F2EAD9")
        out["wrap"] = wrap_on
        out["align"] = align
        out["valign"] = valign
        out["w"] = w
        out["h"] = h
        if props.get("font_size"):
            fscale = round(max(0.4, min(6.0, fsize / 17.0)), 2)
            if abs(fscale - 1.0) > 0.01:
                out["font_scale"] = fscale
        if pos is not None and (align != "left" or valign != "top"):
            est_tw, est_th = _estimate_text_size(txt, fsize, w, wrap_on)
            dx = max(0.0, (w - est_tw) * 0.5) if align == "center" else (max(0.0, w - est_tw) if align == "right" else 0.0)
            dy = max(0.0, (h - est_th) * 0.5) if valign == "center" else (max(0.0, h - est_th) if valign == "bottom" else 0.0)
            out["pos"] = [round(float(pos[0]) + dx, 1), round(float(pos[1]) + dy, 1)]
            if dx > 0.0 and wrap_on:
                out["w"] = max(16.0, round(w - dx + 2.0, 1))
    elif wtype == "button":
        out["label"] = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("label", "按钮")), data)
        out["action"] = action or f"ui:{wid}"
        out["w"] = w
        out["h"] = h
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("text_color"):
            out["text_color"] = str(props["text_color"])
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset(str(props["bg_texture"]))
            _attach_slice_and_uv(out, props)
        if props.get("icon"):
            out["icon"] = _resolve_asset(str(props["icon"]))
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "checkbox":
        out["label"] = _render_tpl(str(props.get("label", "启用选项")), data)
        out["checked"] = bool(data[bind_key]) if (bind_key and bind_key in data) else bool(props.get("checked", True))
        out["action"] = action or f"ui:{wid}"
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("text_color"):
            out["text_color"] = str(props["text_color"])
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "slider":
        s_min = float(props.get("min", 0.0) or 0.0)
        s_max = float(props.get("max", 1.0) if props.get("max") is not None else 1.0)
        if s_max <= s_min:
            s_max = s_min + 1.0
        raw_v = data[bind_key] if (bind_key and bind_key in data) else props.get("value", s_min)
        try:
            s_val = float(raw_v)
        except (TypeError, ValueError):
            s_val = s_min
        out["label"] = _render_tpl(str(props.get("label", "")), data)
        out["value"] = max(s_min, min(s_max, s_val))
        out["min"] = s_min
        out["max"] = s_max
        out["format"] = str(props.get("format") or "%.2f")
        out["w"] = w
        out["action"] = action or f"ui:{wid}"
        if props.get("color"):
            out["color"] = str(props["color"])
        if props.get("disabled"):
            out["disabled"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "input_text":
        out["label"] = _render_tpl(str(props.get("label", "")), data)
        out["value"] = str(data[bind_key]) if (bind_key and bind_key in data) else _render_tpl(str(props.get("value", "")), data)
        out["hint"] = _render_tpl(str(props.get("hint", "")), data)
        out["max_len"] = max(8, int(props.get("max_len", 128) or 128))
        out["w"] = w
        out["action"] = action or f"ui:{wid}"
        if props.get("disabled"):
            out["disabled"] = True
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
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset(str(props["bg_texture"]))
            _attach_slice_and_uv(out, props)
        if props.get("fill_texture"):
            out["fill_texture"] = _resolve_asset(str(props["fill_texture"]))
        out["w"] = w
        out["h"] = h
    elif wtype == "icon_slot":
        raw_icon = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["path"] = _resolve_asset(raw_icon)
        out["w"] = w
        out["h"] = h
        if action:
            out["action"] = action
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset(str(props["bg_texture"]))
            _attach_slice_and_uv(out, props)
        if props.get("frame_texture"):
            out["frame_texture"] = _resolve_asset(str(props["frame_texture"]))
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("glow_border"):
            out["glow_border"] = str(props["glow_border"])
        if props.get("corner_text"):
            out["corner_text"] = _render_tpl(str(props["corner_text"]), data)
        if props.get("hotkey"):
            out["hotkey"] = _render_tpl(str(props["hotkey"]), data)
        if props.get("charges"):
            out["charges"] = _render_tpl(str(props["charges"]), data)
        if props.get("circle_mask"):
            out["circle_mask"] = True
        if tooltip:
            out["tooltip"] = tooltip
    elif wtype == "image":
        raw_img = str(data[bind_key]) if (bind_key and bind_key in data) else str(props.get("path", ""))
        out["type"] = "image"
        out["path"] = _resolve_asset(raw_img)
        out["w"] = w
        out["h"] = h
        out["alpha"] = max(0.0, min(1.0, float(props.get("alpha", 1.0))))
        if props.get("border_color") and str(props["border_color"]).strip().upper() != "#00000000":
            out["border_color"] = str(props["border_color"])
        _attach_slice_and_uv(out, props)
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
        out["w"] = w
        out["h"] = h
        lfs = float(props.get("left_font_size", 15) or 15)
        rfs = float(props.get("right_font_size", 15) or 15)
        lscale = round(max(0.4, min(6.0, lfs / 17.0)), 2)
        rscale = round(max(0.4, min(6.0, rfs / 17.0)), 2)
        out["left_font_size"] = int(round(lfs))
        out["right_font_size"] = int(round(rfs))
        out["left_font_scale"] = lscale
        out["right_font_scale"] = rscale
        if abs(lscale - rscale) <= 0.01 and abs(lscale - 1.0) > 0.01:
            out["font_scale"] = lscale
    elif wtype == "header_banner":
        out["left"] = _render_tpl(str(props.get("left", "")), data)
        out["right"] = _render_tpl(str(props.get("right", "")), data)
        out["accent"] = str(props.get("accent") or "#D9A844")
        if props.get("bg_left"):
            out["bg_left"] = str(props["bg_left"])
        if props.get("bg_right"):
            out["bg_right"] = str(props["bg_right"])
        banner_tex = str(props.get("bg_texture") or props.get("banner") or "").strip()
        if banner_tex:
            out["bg_texture"] = _resolve_asset(banner_tex)
            _attach_slice_and_uv(out, props)
        if props.get("icon"):
            out["icon"] = _resolve_asset(str(props["icon"]))
        # 防 CJK 标题胶囊（如 left_guide_header_pill）在 720p~1440p 宽度过窄发生文字溢框/裁切
        if bool(props.get("auto_cjk_width", False)) or "header_pill" in wid.lower() or "guide_pill" in wid.lower():
            from ui.u14_imgui_bridge import estimate_cjk_pill_width

            fs = float(props.get("font_size") or 17.0)
            combined_txt = out["left"] + ("  " + out["right"] if out["right"] else "")
            w = max(w, estimate_cjk_pill_width(combined_txt, font_size=fs, pad_x=36.0, min_width=w))
        out["w"] = w
        out["h"] = h
    elif wtype == "separator":
        if props.get("color"):
            out["color"] = str(props["color"])
        out["w"] = w
    elif wtype == "sparkline":
        vals = props.get("values") or [0.0, 0.0]
        if bind_key and isinstance(data.get(bind_key), (list, tuple)):
            vals = [float(v) for v in data[bind_key]]
        out["values"] = [float(v) for v in vals] if vals else [0.0, 0.0]
        out["color"] = str(props.get("color") or "#66EE99")
        out["overlay"] = _render_tpl(str(props.get("overlay", "")), data)
        out["w"] = w
        out["h"] = h
    elif wtype == "button_row":
        raw_btns = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("buttons") or [])
        default_bg = str(props.get("bg_texture") or "").strip()
        c_btns = []
        for idx, b in enumerate(raw_btns):
            if not isinstance(b, dict):
                continue
            cb: Dict[str, Any] = {
                "id": str(b.get("id") or f"{wid}_b{idx}"),
                "label": _render_tpl(str(b.get("label") or f"按钮{idx + 1}"), data),
                "action": _render_tpl(str(b.get("action") or f"{wid}:b{idx}"), data),
            }
            if b.get("color"):
                cb["color"] = str(b["color"])
            if b.get("text_color"):
                cb["text_color"] = str(b["text_color"])
            b_tex = str(b.get("bg_texture") or default_bg).strip()
            if b_tex:
                cb["bg_texture"] = _resolve_asset(b_tex)
                _attach_slice_and_uv(cb, b if b.get("bg_texture") else props)
            if b.get("icon"):
                cb["icon"] = _resolve_asset(str(b["icon"]))
            if b.get("tooltip"):
                cb["tooltip"] = _render_tpl(str(b["tooltip"]), data)
            c_btns.append(cb)
        out["w"] = w
        out["h"] = h
        out["buttons"] = c_btns
    elif wtype == "tabs":
        raw_items = props.get("items") or []
        active_idx = int(data[bind_key]) if (bind_key and bind_key in data and isinstance(data[bind_key], int)) else int(props.get("active_index", 0) or 0)
        def_bg = str(props.get("bg_texture") or "").strip()
        def_act_bg = str(props.get("active_bg_texture") or "").strip()
        c_tabs = []
        for idx, it in enumerate(raw_items):
            if not isinstance(it, dict):
                continue
            is_act = idx == active_idx
            ct: Dict[str, Any] = {
                "id": str(it.get("id") or f"{wid}_t{idx}"),
                "label": _render_tpl(str(it.get("label") or f"页签{idx + 1}"), data),
                "active": is_act,
                "action": _render_tpl(str(it.get("action") or f"{wid}:tab:{idx}"), data),
                "w": float(it.get("w", 110) or 110),
            }
            t_tex = str((it.get("active_bg_texture") or def_act_bg) if is_act else (it.get("bg_texture") or def_bg)).strip()
            if not t_tex:
                t_tex = str(it.get("bg_texture") or def_bg).strip()
            if t_tex:
                ct["bg_texture"] = _resolve_asset(t_tex)
                _attach_slice_and_uv(ct, it if (it.get("bg_texture") or it.get("active_bg_texture")) else props)
            if it.get("icon"):
                ct["icon"] = _resolve_asset(str(it["icon"]))
            c_tabs.append(ct)
        out["w"] = w
        out["h"] = h
        out["items"] = c_tabs
    elif wtype == "grid":
        raw_cards = data[bind_key] if (bind_key and isinstance(data.get(bind_key), list)) else (props.get("cards") or [])
        card_h = float(props.get("card_h", 116) or 116)
        def_cbg = str(props.get("card_bg_texture") or "").strip()
        def_bbg = str(props.get("btn_bg_texture") or "").strip()
        c_cards = []
        for idx, c in enumerate(raw_cards):
            if not isinstance(c, dict):
                continue
            cc: Dict[str, Any] = {
                "id": str(c.get("id") or f"{wid}_c{idx}"),
                "title": _render_tpl(str(c.get("title") or ""), data),
                "subtitle": _render_tpl(str(c.get("subtitle") or ""), data),
                "desc": _render_tpl(str(c.get("desc") or ""), data),
                "btn_label": _render_tpl(str(c.get("btn_label") or "选择"), data),
                "action": _render_tpl(str(c.get("action") or f"{wid}:pick:{idx}"), data),
                "accent_color": str(c.get("accent_color") or "#D9A844"),
                "h": float(c.get("h", card_h) or card_h),
            }
            c_tex = str(c.get("bg_texture") or def_cbg).strip()
            if c_tex:
                cc["bg_texture"] = _resolve_asset(c_tex)
                _attach_slice_and_uv(
                    cc,
                    c if c.get("bg_texture") else {"bg_slice": props.get("card_bg_slice"), "bg_slice_px": props.get("card_bg_slice_px")},
                )
            if c.get("banner"):
                cc["banner"] = _resolve_asset(str(c["banner"]))
            if c.get("icon"):
                cc["icon"] = _resolve_asset(str(c["icon"]))
            cb_tex = str(c.get("btn_bg_texture") or def_bbg).strip()
            if cb_tex:
                cc["btn_bg_texture"] = _resolve_asset(cb_tex)
            for opt_ck in ("title_color", "sub_color", "btn_color", "border_color"):
                if c.get(opt_ck):
                    cc[opt_ck] = str(c[opt_ck])
            if c.get("selected"):
                cc["selected"] = True
            if c.get("tooltip"):
                cc["tooltip"] = _render_tpl(str(c["tooltip"]), data)
            c_cards.append(cc)
        out["w"] = w
        out["h"] = h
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
    """将 .ui.json 文档编译为 (win_id, win_spec) 列表，单窗口内使用 pos: [x, y] 绝对定位，直接提交给 imgui_overlay。"""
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

    by_id: Dict[str, Dict[str, Any]] = {
        str(n.get("id") or ""): n for n in widgets if isinstance(n, dict) and n.get("id")
    }
    kids_map: Dict[str, List[Dict[str, Any]]] = {wid: [] for wid in by_id}
    top_nodes: List[Dict[str, Any]] = []

    for n in widgets:
        nid = str(n.get("id") or "")
        pid = str(n.get("parent") or "")
        if pid and pid in by_id and pid != nid:
            # 简单防环
            cur = pid
            seen_c = {nid}
            cyclic = False
            while cur and cur in by_id:
                if cur in seen_c:
                    cyclic = True
                    break
                seen_c.add(cur)
                cur = str(by_id[cur].get("parent") or "")
            if not cyclic:
                kids_map[pid].append(n)
                continue
        top_nodes.append(n)

    resolved_rects: Dict[str, Tuple[float, float, float, float]] = {}

    def _get_abs_rect(wid: str, visiting: set) -> Tuple[float, float, float, float]:
        if wid in resolved_rects:
            return resolved_rects[wid]
        nd = by_id[wid]
        pid = str(nd.get("parent") or "")
        if pid and pid in by_id and pid != wid and pid not in visiting:
            visiting.add(wid)
            px, py, pw_p, ph_p = _get_abs_rect(pid, visiting)
            visiting.discard(wid)
            cx, cy, cw_n, ch_n = _resolve_abs_rect(
                float(nd.get("x", 0)), float(nd.get("y", 0)),
                float(nd.get("w", 100)), float(nd.get("h", 28)),
                str(nd.get("anchor") or "top_left"), pw_p, ph_p,
            )
            rect = (round(px + cx, 1), round(py + cy, 1), cw_n, ch_n)
        else:
            rect = _resolve_abs_rect(
                float(nd.get("x", 0)), float(nd.get("y", 0)),
                float(nd.get("w", 100)), float(nd.get("h", 28)),
                str(nd.get("anchor") or "top_left"), cw, ch,
            )
        resolved_rects[wid] = rect
        return rect

    for _wid in by_id:
        _get_abs_rect(_wid, set())

    def _append_leaf(target_list: List[Dict[str, Any]], wdict: Dict[str, Any]) -> None:
        if (
            wdict.get("type") == "stat_row"
            and isinstance(wdict.get("pos"), list)
            and abs(float(wdict.get("left_font_scale", 1.0)) - float(wdict.get("right_font_scale", 1.0))) > 0.01
        ):
            px, py = float(wdict["pos"][0]), float(wdict["pos"][1])
            sw = float(wdict.get("w", 240.0))
            sh = float(wdict.get("h", 26.0))
            lfs = float(wdict.get("left_font_size", 15.0))
            rfs = float(wdict.get("right_font_size", 15.0))
            ltxt = str(wdict.get("left", ""))
            rtxt = str(wdict.get("right", ""))
            _lw, lh = _estimate_text_size(ltxt, lfs, sw, False)
            rw, rh = _estimate_text_size(rtxt, rfs, sw, False)
            ldy = max(0.0, (sh - lh) * 0.5)
            rdy = max(0.0, (sh - rh) * 0.5)
            rdx = max(0.0, sw - rw)
            left_w: Dict[str, Any] = {
                "type": "text",
                "id": f"{wdict.get('id', 'stat')}_left",
                "text": ltxt,
                "color": str(wdict.get("left_color") or "#FFCC44"),
                "wrap": False,
                "align": "left",
                "valign": "center",
                "pos": [round(px, 1), round(py + ldy, 1)],
                "w": sw,
                "h": sh,
            }
            if abs(float(wdict["left_font_scale"]) - 1.0) > 0.01:
                left_w["font_scale"] = float(wdict["left_font_scale"])
            right_w: Dict[str, Any] = {
                "type": "text",
                "id": f"{wdict.get('id', 'stat')}_right",
                "text": rtxt,
                "color": str(wdict.get("right_color") or "#E6ECF5"),
                "wrap": False,
                "align": "right",
                "valign": "center",
                "pos": [round(px + rdx, 1), round(py + rdy, 1)],
                "w": sw,
                "h": sh,
            }
            if abs(float(wdict["right_font_scale"]) - 1.0) > 0.01:
                right_w["font_scale"] = float(wdict["right_font_scale"])
            target_list.append(left_w)
            target_list.append(right_w)
            return
        target_list.append(wdict)

    def _compile_children(
        parent_node: Dict[str, Any],
        pw: float,
        ph: float,
        *,
        offset: Tuple[float, float] = (0.0, 0.0),
        force_mode: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        pid = str(parent_node.get("id") or "")
        props = parent_node.get("props") or {}
        mode = force_mode or str(props.get("layout_mode") or "free")
        kids = [c for c in kids_map.get(pid, []) if _vis(c)]
        compiled: List[Dict[str, Any]] = []
        if mode == "flow":
            ordered = []
            for c in kids:
                cx, cy, cw_c, ch_c = _resolve_abs_rect(
                    float(c.get("x", 0)), float(c.get("y", 0)),
                    float(c.get("w", 100)), float(c.get("h", 28)),
                    str(c.get("anchor") or "top_left"), pw, ph,
                )
                ordered.append((cy, cx, cw_c, ch_c, c))
            ordered.sort(key=lambda t: (round(t[0] / 8.0), t[1]))
            prev_y: Optional[float] = None
            for cy, _cx, cw_c, ch_c, c in ordered:
                same_line = prev_y is not None and abs(cy - prev_y) <= 10.0
                if c.get("type") in _CONTAINER_TYPES:
                    compiled.append(_compile_nested(c, cw_c, ch_c, same_line=same_line, pos=None))
                else:
                    compiled.append(_compile_leaf(c, merged, same_line=same_line))
                    if kids_map.get(str(c.get("id") or "")):
                        compiled.extend(_compile_children(c, cw_c, ch_c, force_mode="flow"))
                prev_y = cy
        else:
            ox, oy = offset
            for c in kids:
                cx, cy, cw_c, ch_c = _resolve_abs_rect(
                    float(c.get("x", 0)), float(c.get("y", 0)),
                    float(c.get("w", 100)), float(c.get("h", 28)),
                    str(c.get("anchor") or "top_left"), pw, ph,
                )
                acx, acy = round(ox + cx, 1), round(oy + cy, 1)
                if c.get("type") in _CONTAINER_TYPES:
                    compiled.append(_compile_nested(c, cw_c, ch_c, same_line=False, pos=(acx, acy)))
                else:
                    _append_leaf(compiled, _compile_leaf(c, merged, pos=(acx, acy)))
                    if kids_map.get(str(c.get("id") or "")):
                        compiled.extend(_compile_children(c, cw_c, ch_c, offset=(acx, acy), force_mode="free"))
        return compiled

    def _compile_nested(
        node: Dict[str, Any],
        w: float,
        h: float,
        *,
        same_line: bool,
        pos: Optional[Tuple[float, float]],
    ) -> Dict[str, Any]:
        props = node.get("props") or {}
        is_clip = node.get("type") == "clip_box"
        out: Dict[str, Any] = {
            "type": "clip_box",
            "id": str(node.get("id") or "clip_box"),
            "w": round(w, 1),
            "h": round(h, 1),
            "scroll": bool(props.get("scroll", True)) if is_clip else (not bool(props.get("no_scrollbar", True))),
            "border": bool(props.get("border", True)) if is_clip else (float(props.get("border_size", 1.0)) > 0),
            "layout_mode": str(props.get("layout_mode") or "free"),
            "children": _compile_children(node, w, h),
        }
        if pos is not None:
            out["pos"] = [round(float(pos[0]), 1), round(float(pos[1]), 1)]
        elif same_line:
            out["same_line"] = True
        if props.get("bg_color"):
            out["bg_color"] = str(props["bg_color"])
        if "bg_alpha" in props:
            out["bg_alpha"] = float(props.get("bg_alpha", 0.72))
        if props.get("border_color"):
            out["border_color"] = str(props["border_color"])
        if props.get("bg_texture"):
            out["bg_texture"] = _resolve_asset(str(props["bg_texture"]))
            _attach_slice_and_uv(out, props)
        return out

    windows: List[Tuple[str, Dict[str, Any]]] = []
    leaf_run: List[Tuple[Dict[str, Any], Tuple[float, float, float, float]]] = []
    run_idx = 0

    def _collect_top_leaf_subtree(cur: Dict[str, Any]) -> None:
        if not _vis(cur):
            return
        cid = str(cur.get("id") or "")
        r = resolved_rects.get(cid) or _resolve_abs_rect(
            float(cur.get("x", 0)), float(cur.get("y", 0)),
            float(cur.get("w", 100)), float(cur.get("h", 28)),
            str(cur.get("anchor") or "top_left"), cw, ch,
        )
        leaf_run.append((cur, r))
        if cur.get("type") in _CONTAINER_TYPES:
            return
        for ch_n in kids_map.get(cid, []):
            _collect_top_leaf_subtree(ch_n)

    def _flush_leaf_run() -> None:
        nonlocal leaf_run, run_idx
        if not leaf_run:
            return
        run_idx += 1
        if len(leaf_run) == 1 and leaf_run[0][0].get("type") == "image":
            node, (ax, ay, w, h) = leaf_run[0]
            amode = str(node.get("action_mode") or "none")
            if amode == "none" or not node.get("action"):
                props = node.get("props") or {}
                bk = str(node.get("bind_key") or "").strip()
                raw_img = str(merged[bk]) if (bk and bk in merged) else str(props.get("path", ""))
                bcol = str(props.get("border_color") or "").strip()
                has_border = bool(bcol and bcol.upper() != "#00000000")
                spec_img: Dict[str, Any] = {
                    "title": str(node.get("name") or node.get("id") or "image"),
                    "x": ax, "y": ay, "w": max(8.0, w), "h": max(8.0, h),
                    "no_titlebar": True, "no_scrollbar": True, "no_inputs": True,
                    "border_size": 1.0 if has_border else 0.0,
                    "padding": [0, 0],
                    "bg_alpha": max(0.0, min(1.0, float(props.get("alpha", 1.0)))),
                    "bg_texture": _resolve_asset(raw_img),
                    "visible": True,
                    "widgets": [],
                }
                _attach_slice_and_uv(spec_img, props)
                if has_border:
                    spec_img["border_color"] = bcol
                windows.append((f"{prefix}__{node.get('id', 'img')}", spec_img))
                leaf_run = []
                return

        rects = leaf_run
        min_x = min(r[0] for _, r in rects)
        min_y = min(r[1] for _, r in rects)
        max_x = max(r[0] + r[2] for _, r in rects)
        max_y = max(r[1] + r[3] for _, r in rects)
        any_inter = any(
            (n.get("type") in _CONTAINER_TYPES)
            or (str(n.get("type") or "") in ("button", "icon_slot", "model3d", "image", "button_row", "tabs", "grid", "minimap", "checkbox", "slider", "input_text")
                and str(n.get("action_mode") or "callback") != "none")
            for n, _ in rects
        )
        compiled_w: List[Dict[str, Any]] = []
        for n, r in rects:
            rel_pos = (r[0] - min_x, r[1] - min_y)
            if n.get("type") in _CONTAINER_TYPES:
                compiled_w.append(_compile_nested(n, r[2], r[3], same_line=False, pos=rel_pos))
            else:
                _append_leaf(compiled_w, _compile_leaf(n, merged, pos=rel_pos))
        wid = f"{prefix}__{leaf_run[0][0].get('id', 'w')}" if len(leaf_run) == 1 else f"{prefix}__layer_{run_idx}"
        windows.append((wid, {
            "title": str(leaf_run[0][0].get("name") or wid),
            "x": round(min_x, 1),
            "y": round(min_y, 1),
            "w": max(16.0, round(max_x - min_x + 2.0, 1)),
            "h": max(16.0, round(max_y - min_y + 2.0, 1)),
            "no_titlebar": True,
            "no_scrollbar": True,
            "no_inputs": not any_inter,
            "border_size": 0.0,
            "padding": [0, 0],
            "bg_alpha": 0.0,
            "layout_mode": "free",
            "visible": True,
            "widgets": compiled_w,
        }))
        leaf_run = []

    for n in top_nodes:
        if not _vis(n):
            continue
        if n.get("type") not in _CONTAINER_TYPES:
            _collect_top_leaf_subtree(n)
            continue
        _flush_leaf_run()

        pid = str(n.get("id") or "panel")
        px, py, pw, ph = _resolve_abs_rect(
            float(n.get("x", 0)), float(n.get("y", 0)),
            float(n.get("w", 400)), float(n.get("h", 240)),
            str(n.get("anchor") or "top_left"), cw, ch,
        )
        props = n.get("props") or {}
        is_clip = n.get("type") == "clip_box"
        mode = str(props.get("layout_mode") or "free")
        no_inputs = bool(props.get("no_inputs", False))

        spec: Dict[str, Any] = {
            "title": _render_tpl(str(props.get("title") or n.get("name") or pid), merged),
            "x": px, "y": py, "w": pw, "h": ph,
            "no_titlebar": True if is_clip else bool(props.get("no_titlebar", True)),
            "no_scrollbar": (not bool(props.get("scroll", True))) if is_clip else bool(props.get("no_scrollbar", True)),
            "no_inputs": no_inputs,
            "modal_dim": False if is_clip else bool(props.get("modal_dim", False)),
            "bg_alpha": float(props.get("bg_alpha", 0.72 if is_clip else 0.90)),
            "border_size": (1.0 if props.get("border", True) else 0.0) if is_clip else float(props.get("border_size", 1.0)),
            "padding": [0, 0] if mode == "free" else list(props.get("padding") or [10, 8]),
            "layout_mode": mode,
            "visible": True,
            "widgets": _compile_children(n, pw, ph),
        }
        if props.get("bg_color"):
            spec["bg_color"] = str(props["bg_color"])
        for opt_k in ("border_color", "accent_color", "glow_border", "anim"):
            val_opt = str(props.get(opt_k) or "").strip()
            if val_opt and val_opt.upper() != "#00000000":
                spec[opt_k] = val_opt
        if float(props.get("pulse_speed", 0.0) or 0.0) > 0:
            spec["pulse_speed"] = float(props["pulse_speed"])
        if props.get("bg_texture"):
            spec["bg_texture"] = _resolve_asset(str(props["bg_texture"]))
            _attach_slice_and_uv(spec, props)

        windows.append((f"{prefix}__{pid}", spec))

    _flush_leaf_run()
    return windows


def _read_layout_doc_from_resources(filename: str) -> Optional[Dict[str, Any]]:
    """发布版 scripts.dll 回退读取：通过 importlib.resources 从内存包 ui_layouts 读取 .ui.json。"""
    try:
        import importlib.resources as _res

        root = _res.files("ui_layouts")
        target = root.joinpath(filename)
        if target.is_file():
            return json.loads(target.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def _list_resource_layouts() -> List[Tuple[str, Dict[str, Any]]]:
    """发布版 scripts.dll 回退扫描：通过 importlib.resources 枚举 ui_layouts 下全部 *.ui.json。"""
    out: List[Tuple[str, Dict[str, Any]]] = []
    try:
        import importlib.resources as _res

        root = _res.files("ui_layouts")
        items = sorted(root.iterdir(), key=lambda x: str(getattr(x, "name", "")))
        for entry in items:
            name = str(getattr(entry, "name", ""))
            if not name.endswith(".ui.json"):
                continue
            try:
                doc = json.loads(entry.read_text(encoding="utf-8"))
                if isinstance(doc, dict):
                    lid = str(doc.get("id") or name[:-8])
                    out.append((lid, doc))
            except Exception:
                continue
    except Exception:
        pass
    return out


def _resolve_layout_file(name_or_path: str | Path) -> Path:
    p = Path(name_or_path)
    if p.is_file():
        return p
    raw = str(name_or_path).strip()
    if not raw.endswith(".ui.json"):
        raw = f"{raw}.ui.json"
    env_dir = os.environ.get("WAR3PY_UI_LAYOUTS_DIR", "").strip()
    bases: List[Path] = []
    if env_dir:
        bases.append(Path(env_dir))
    bases.extend([_SRC_ROOT / "ui_layouts", _PROJECT_ROOT / "src" / "ui_layouts", _PROJECT_ROOT / "ui_layouts"])
    for base in bases:
        cand = base / raw
        if cand.is_file():
            return cand
    return bases[0] / raw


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
_WINDOW_BINDINGS: Dict[str, Dict[str, Any]] = {}
_BINDING_WATCH_TIMER: Any = None
_LIVE_ECHO_CALLBACK: Optional[Callable[[str], None]] = None
_LIVE_ECHO_HOOKED: bool = False

_INPLACE_STYLE_KEYS = (
    "title",
    "x",
    "y",
    "w",
    "h",
    "no_titlebar",
    "no_scrollbar",
    "no_inputs",
    "modal_dim",
    "bg_alpha",
    "bg_color",
    "border_color",
    "accent_color",
    "glow_border",
    "border_size",
    "padding",
    "bg_texture",
    "bg_uv",
    "bg_slice",
    "bg_slice_px",
    "anim",
    "pulse_speed",
)


def set_live_event_echo(callback: Optional[Callable[[str], None]]) -> None:
    """注册 15679 双向联调事件回显钩子：局内点击任意 ImGui 控件时通知 Studio 高亮对应控件。"""
    global _LIVE_ECHO_CALLBACK, _LIVE_ECHO_HOOKED
    _LIVE_ECHO_CALLBACK = callback
    if callback is not None and not _LIVE_ECHO_HOOKED:
        _LIVE_ECHO_HOOKED = True

        def _on_any_ev(ev: str) -> None:
            if _LIVE_ECHO_CALLBACK is not None and (_LIVE_PREVIEW_WINS or _ACTIVE_VIEWS or _WINDOW_BINDINGS):
                try:
                    _LIVE_ECHO_CALLBACK(ev)
                except Exception:
                    pass

        imgui_overlay.on_action("", _on_any_ev)


def _load_layout_doc_any(name_or_path: str | Path) -> Tuple[Dict[str, Any], Optional[Path]]:
    """统一读取 .ui.json：优先磁盘（含 WAR3PY_UI_LAYOUTS_DIR），缺失时回退 importlib.resources（发布版 scripts.dll）。"""
    p = _resolve_layout_file(name_or_path)
    if p.is_file():
        return json.loads(p.read_text(encoding="utf-8")), p
    raw = str(name_or_path).strip()
    fname = Path(raw).name
    if not fname.endswith(".ui.json"):
        fname = f"{fname}.ui.json"
    res_doc = _read_layout_doc_from_resources(fname)
    if res_doc is not None:
        return res_doc, None
    raise FileNotFoundError(f"找不到 UI 布局文件: {name_or_path} (磁盘与 ui_layouts 包内均不存在)")


def load_ui_layout(
    name_or_path: str | Path,
    *,
    data: Optional[Dict[str, Any]] = None,
    visible: bool = True,
) -> ImGuiLayoutView:
    """从 src/ui_layouts/<name>.ui.json（或发布版 scripts.dll 资源包）加载并返回一个 ImGuiLayoutView 实例。"""
    doc, src_path = _load_layout_doc_any(name_or_path)
    return ImGuiLayoutView(doc, source_path=src_path, data=data, visible=visible)


def _extract_panel_spec_from_doc(
    doc: Dict[str, Any],
    panel_id: str = "",
    data: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    probe_prefix = "probe"
    compiled = compile_layout_windows(doc, data, win_prefix=probe_prefix)
    if not compiled:
        return None
    if panel_id:
        head = f"{probe_prefix}__"
        for wid, spec in compiled:
            tail = wid[len(head):] if wid.startswith(head) else wid
            if tail == panel_id or wid == panel_id:
                return spec
    return compiled[0][1]


def _ensure_binding_watcher(watch_ms: int = 500) -> None:
    global _BINDING_WATCH_TIMER
    is_release = bool(os.environ.get("WAR3PY_RELEASE", "").strip())
    if is_release or _BINDING_WATCH_TIMER is not None:
        return
    try:
        from core.m05_timer import timer_loop

        _BINDING_WATCH_TIMER = timer_loop(max(250, int(watch_ms)), lambda _t=None: _poll_bound_layouts())
    except Exception:
        _BINDING_WATCH_TIMER = None


def _poll_bound_layouts() -> int:
    """开发期定时监听已通过 bind_window_layout 绑定的 .ui.json 磁盘改动并原地热重载真实窗口。"""
    changed = 0
    for win_id, info in list(_WINDOW_BINDINGS.items()):
        sp = info.get("source_path")
        if not isinstance(sp, Path) or not sp.is_file():
            continue
        try:
            mt = sp.stat().st_mtime_ns
        except OSError:
            continue
        if mt == info.get("mtime_ns"):
            continue
        try:
            doc = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        info["mtime_ns"] = mt
        info["doc"] = doc
        _apply_doc_to_real_window(win_id, doc, panel_id=str(info.get("panel_id") or ""))
        cb = info.get("on_reload")
        if callable(cb):
            try:
                cb(doc)
            except Exception:
                pass
        changed += 1
    if changed:
        imgui_overlay.flush()
    return changed


def bind_window_layout(
    win_id: str,
    layout_id_or_path: str | Path,
    *,
    panel_id: str = "",
    on_reload: Optional[Callable[[Dict[str, Any]], None]] = None,
    auto_watch: bool = True,
    watch_ms: int = 500,
) -> Optional[Dict[str, Any]]:
    """
    将手写 ImGui 真实窗口（win_id）原地绑定到 .ui.json 布局：
    - 读取当前布局几何与皮肤覆盖；
    - 开发期自动监听磁盘改动热重载；
    - 15679 实时联调 ui_live_update 命中时直接原地移动/重绘该真实窗口（不叠 uil_live_* 重影）。
    """
    try:
        doc, src_path = _load_layout_doc_any(layout_id_or_path)
    except Exception:
        return None
    lid = str(doc.get("id") or Path(str(layout_id_or_path)).stem)
    mt = src_path.stat().st_mtime_ns if (src_path is not None and src_path.is_file()) else 0
    _WINDOW_BINDINGS[str(win_id)] = {
        "layout_id": lid,
        "panel_id": str(panel_id or win_id),
        "source_path": src_path,
        "mtime_ns": mt,
        "doc": doc,
        "on_reload": on_reload,
    }
    if auto_watch and src_path is not None:
        _ensure_binding_watcher(watch_ms)
    return doc


def unbind_window_layout(win_id: str) -> None:
    _WINDOW_BINDINGS.pop(str(win_id), None)


def apply_layout_override(win_id: str, spec: Dict[str, Any], *, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """将已绑定 .ui.json 的几何与皮肤参数原地合入真实窗口 spec（保留调用方实时业务 widgets）。"""
    info = _WINDOW_BINDINGS.get(str(win_id))
    if not info or not isinstance(info.get("doc"), dict):
        return spec
    override = _extract_panel_spec_from_doc(info["doc"], panel_id=str(info.get("panel_id") or win_id), data=data)
    if override is None:
        return spec
    merged_spec = dict(spec)
    for k in _INPLACE_STYLE_KEYS:
        if k in override:
            merged_spec[k] = override[k]
    return merged_spec


def _apply_doc_to_real_window(
    win_id: str,
    doc: Dict[str, Any],
    *,
    panel_id: str = "",
    data: Optional[Dict[str, Any]] = None,
) -> bool:
    existing_wins = getattr(imgui_overlay, "_windows", None)
    if not isinstance(existing_wins, dict) or win_id not in existing_wins:
        return False
    override = _extract_panel_spec_from_doc(doc, panel_id=panel_id or win_id, data=data)
    cur = dict(existing_wins[win_id])
    if override is None:
        cur["visible"] = False
        imgui_overlay.set_window(win_id, cur)
        return True
    cur["visible"] = True
    for k in _INPLACE_STYLE_KEYS:
        if k in override:
            cur[k] = override[k]
    # 若该实时窗口原本没有业务自绘 widgets，或设计器文档给出了新 widgets 且未绑定自定义 on_reload，则保留业务 widgets 仅做原地移动/换肤，
    # 若原窗口本身为空则直接写入编译后的 widgets
    if not cur.get("widgets") and override.get("widgets"):
        cur["widgets"] = override["widgets"]
    imgui_overlay.set_window(win_id, cur)
    return True


def _inplace_live_update(
    lid: str,
    doc: Dict[str, Any],
    data: Optional[Dict[str, Any]] = None,
) -> int:
    """
    原地实时联调核心：优先命中已绑定窗口或魔兽 imgui_overlay._windows 中已存在的同名真实窗口，
    直接原地移动/缩放/换肤真实窗口并清理任何旧 uil_live_* 重影。返回命中的真实窗口数（0 表示未命中）。
    """
    hit_count = 0
    matched_win_ids: Set[str] = set()

    # 1. 优先命中通过 bind_window_layout 显式绑定的真实窗口
    for wid, info in list(_WINDOW_BINDINGS.items()):
        if info.get("layout_id") == lid:
            info["doc"] = dict(doc)
            if _apply_doc_to_real_window(wid, doc, panel_id=str(info.get("panel_id") or wid), data=data):
                matched_win_ids.add(wid)
                hit_count += 1
            cb = info.get("on_reload")
            if callable(cb):
                try:
                    cb(doc)
                except Exception:
                    pass

    # 2. 直接命中 imgui_overlay._windows 中现存同名真实窗口（如抓屏回来的 ig_match_hud / ig_shop 等）
    existing_wins = getattr(imgui_overlay, "_windows", None)
    if isinstance(existing_wins, dict) and existing_wins:
        match_prefix = "match"
        head = f"{match_prefix}__"
        compiled = compile_layout_windows(doc, data, win_prefix=match_prefix)
        for cwid, cspec in compiled:
            tail = cwid[len(head):] if cwid.startswith(head) else cwid
            target_wid = ""
            if tail in existing_wins and not tail.startswith("uil_live_"):
                target_wid = tail
            elif len(compiled) == 1 and lid in existing_wins and not lid.startswith("uil_live_"):
                target_wid = lid
            if target_wid and target_wid not in matched_win_ids:
                cur = dict(existing_wins[target_wid])
                cur["visible"] = True
                for k in _INPLACE_STYLE_KEYS:
                    if k in cspec:
                        cur[k] = cspec[k]
                if not cur.get("widgets") and cspec.get("widgets"):
                    cur["widgets"] = cspec["widgets"]
                imgui_overlay.set_window(target_wid, cur)
                matched_win_ids.add(target_wid)
                hit_count += 1

        # 2b. 若设计器中把某个顶层容器设为隐藏（visible=False），同步将魔兽中同名真实窗口置为 visible=False
        merged_d: Dict[str, Any] = {}
        if isinstance(doc.get("preview_data"), dict):
            merged_d.update(doc["preview_data"])
        if isinstance(data, dict):
            merged_d.update(data)
        for wn in doc.get("widgets", []) if isinstance(doc.get("widgets"), list) else []:
            if not isinstance(wn, dict) or wn.get("type") not in _CONTAINER_TYPES or wn.get("parent"):
                continue
            wid_n = str(wn.get("id") or "")
            if not wid_n or wid_n in matched_win_ids or wid_n.startswith("uil_live_"):
                continue
            vk = str(wn.get("visible_key") or "").strip()
            is_vis = bool(wn.get("visible", True)) and (bool(merged_d[vk]) if (vk and vk in merged_d) else True)
            if not is_vis and wid_n in existing_wins:
                cur = dict(existing_wins[wid_n])
                cur["visible"] = False
                imgui_overlay.set_window(wid_n, cur)
                matched_win_ids.add(wid_n)
                hit_count += 1

    # 命中真实窗口时，自动清理历史 uil_live_<lid>* 重影窗口
    if hit_count > 0:
        stale_ghosts = _LIVE_PREVIEW_WINS.pop(lid, set())
        for gw in stale_ghosts:
            imgui_overlay.remove_window(gw)
        imgui_overlay.flush()
    return hit_count


def apply_live_preview(
    layout_id: str,
    doc: Dict[str, Any],
    *,
    data: Optional[Dict[str, Any]] = None,
) -> int:
    """
    供 15679 studio_bridge 调用：将 PY作图小助手 正在编辑的布局即时推送到魔兽局内 ImGui。
    1. 若局内已有同 layout_id 的存活 ImGuiLayoutView，直接原地热替换其布局（保留实时业务数据）；
    2. 若命中已绑定窗口或魔兽 imgui_overlay._windows 现存同名真实窗口，直接原地更新真实窗口，绝不叠加 uil_live_* 重影；
    3. 否则作为独立实时预览层渲染，自动清理旧控件窗口并立刻 flush。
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

    inplace_n = _inplace_live_update(lid, doc, data=data)
    if inplace_n > 0:
        return inplace_n

    prefix = f"uil_live_{lid}"
    compiled = compile_layout_windows(doc, data, win_prefix=prefix)
    prev_ids = set(_LIVE_PREVIEW_WINS.get(lid, set()))
    # 同步扫描 imgui_overlay._windows 中所有残留的 uil_live_* 窗口（防止切换布局、修改布局 ID 或热重载后留僵尸窗口）
    existing_wins = getattr(imgui_overlay, "_windows", None)
    if isinstance(existing_wins, dict):
        for wkey in list(existing_wins.keys()):
            if isinstance(wkey, str) and wkey.startswith("uil_live_"):
                prev_ids.add(wkey)
    for old_lid, old_set in list(_LIVE_PREVIEW_WINS.items()):
        if old_lid != lid:
            prev_ids.update(old_set)
            _LIVE_PREVIEW_WINS.pop(old_lid, None)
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
    """清除指定（或全部）15679 实时预览窗口（同步扫描 imgui_overlay._windows 杜绝残留）。"""
    removed = 0
    to_remove: Set[str] = set()
    targets = [str(layout_id)] if layout_id else list(_LIVE_PREVIEW_WINS.keys())
    for lid in targets:
        to_remove.update(_LIVE_PREVIEW_WINS.pop(lid, set()))
    existing_wins = getattr(imgui_overlay, "_windows", None)
    if isinstance(existing_wins, dict):
        want_prefix = f"uil_live_{layout_id}__" if layout_id else "uil_live_"
        for wkey in list(existing_wins.keys()):
            if isinstance(wkey, str) and wkey.startswith(want_prefix):
                to_remove.add(wkey)
    for wid in to_remove:
        imgui_overlay.remove_window(wid)
        removed += 1
    if removed:
        imgui_overlay.flush()
    return removed


def _resolve_layouts_dir(layouts_dir: Optional[str | Path] = None) -> Path:
    if layouts_dir is not None:
        return Path(layouts_dir)
    env_dir = os.environ.get("WAR3PY_UI_LAYOUTS_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            return p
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
        """扫描 src/ui_layouts/*.ui.json（发布版自动回退 importlib.resources），自动加载、热重载并清理已删文件。"""
        if self._destroyed:
            return 0
        updated = 0
        if not self._dir.is_dir():
            if initial and not self._views:
                for lid, doc in _list_resource_layouts():
                    self._views[lid] = ImGuiLayoutView(doc, source_path=None, visible=(lid in self._auto_show))
                    updated += 1
            return updated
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
    "apply_layout_override",
    "apply_live_preview",
    "bind_window_layout",
    "compile_layout_windows",
    "load_all_ui_layouts",
    "load_ui_layout",
    "remove_live_preview",
    "set_live_event_echo",
    "unbind_window_layout",
]
