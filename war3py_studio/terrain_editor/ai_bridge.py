"""地形编辑器外部 AI 联动桥接（127.0.0.1:15680 实时 HTTP 服务 + 离线回退 + 标准 MCP stdio Server）。

外部 AI 编码助手（Antigravity / Cursor / Claude Code / Codex 等）可通过两种方式无缝操控地编：
1. 标准 MCP Server：`PY作图小助手.exe terrain-mcp`（支持 JSON-RPC 2.0 newline & Content-Length 协议）
2. 本地 HTTP API / CLI：`PY作图小助手.exe terrain-ai <subcmd>` 或直接请求 `http://127.0.0.1:15680/*`

若小助手桌面端正在运行且开启了「🤖 AI联动」，所有请求自动转发至 3D 视口主线程实时热刷新并支持一键 Ctrl+Z 撤销；
若桌面端未开启，自动无缝回退到离线磁盘模式直接修改地图工程文件（w3e / wpm / doo / w3r）。
"""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .. import __version__
from ..config import StudioConfig
from ..object_editor.store import load_base_templates, load_map_objects
from .ai_ops import (
    SCENE_PRESETS,
    WPM_FLAG_ALIASES,
    apply_terrain_ai_ops,
    audit_pathing,
    inspect_scene,
    render_topdown_map_png,
)
from .store import (
    export_placed_units_json,
    export_regions_json,
    load_doodads_doo,
    load_units_doo,
    load_w3e,
    load_w3r,
    save_doodads_doo,
    save_units_doo,
    save_w3e,
    save_w3r,
    sync_war3map_j_units,
    tile_label_and_rgb,
)

DEFAULT_TERRAIN_AI_PORT = 15680


# ════════════════════════════════════════════════════════════════════════════
# 1. 本地实时 HTTP JSON 桥接服务（仅绑定 127.0.0.1）
# ════════════════════════════════════════════════════════════════════════════

class TerrainAIBridgeServer:
    """运行在后台线程的本地 HTTP 桥接服务，把请求派发到 Qt 主线程安全执行。"""

    def __init__(
        self,
        dispatch_fn: Callable[[str, Dict[str, Any]], Dict[str, Any]],
        host: str = "127.0.0.1",
        port: int = DEFAULT_TERRAIN_AI_PORT,
    ) -> None:
        self._dispatch = dispatch_fn
        self.host = host
        self.port = int(port)
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def is_running(self) -> bool:
        return self._httpd is not None and self._thread is not None and self._thread.is_alive()

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def start(self, port: Optional[int] = None) -> Tuple[bool, str]:
        if port is not None:
            self.port = int(port)
        if self.is_running:
            return True, f"AI 联动服务已在 {self.base_url} 运行中"

        dispatch = self._dispatch

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, _fmt: str, *_args: Any) -> None:
                return

            def _send_json(self, code: int, obj: Dict[str, Any]) -> None:
                raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _read_json_body(self) -> Dict[str, Any]:
                try:
                    clen = int(self.headers.get("Content-Length", "0") or "0")
                except ValueError:
                    clen = 0
                if clen <= 0:
                    return {}
                raw = self.rfile.read(min(clen, 16 * 1024 * 1024))
                if not raw:
                    return {}
                data = json.loads(raw.decode("utf-8"))
                return data if isinstance(data, dict) else {}

            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                route = parsed.path.rstrip("/") or "/"
                qs = {k: v[-1] for k, v in urllib.parse.parse_qs(parsed.query).items() if v}
                route_map = {
                    "/health": "health",
                    "/scene": "scene",
                    "/catalog": "catalog",
                    "/audit": "audit",
                }
                action = route_map.get(route)
                if not action:
                    self._send_json(404, {"ok": False, "error": f"未知路由: {route}"})
                    return
                try:
                    res = dispatch(action, qs)
                    self._send_json(200 if res.get("ok", True) else 400, res)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                route = parsed.path.rstrip("/") or "/"
                route_map = {
                    "/ops": "ops",
                    "/camera": "camera",
                    "/snapshot": "snapshot",
                    "/undo": "undo",
                    "/redo": "redo",
                    "/save": "save",
                }
                action = route_map.get(route)
                if not action:
                    self._send_json(404, {"ok": False, "error": f"未知路由: {route}"})
                    return
                try:
                    payload = self._read_json_body()
                    res = dispatch(action, payload)
                    self._send_json(200 if res.get("ok", True) else 400, res)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})

        try:
            self._httpd = ThreadingHTTPServer((self.host, self.port), _Handler)
            self.port = int(self._httpd.server_address[1])
            self._httpd.daemon_threads = True
            self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True, name="TerrainAIBridge")
            self._thread.start()
            return True, f"AI 联动服务已启动：{self.base_url}"
        except OSError as exc:
            self._httpd = None
            self._thread = None
            return False, f"端口 {self.port} 启动失败：{exc}"

    def stop(self) -> None:
        if self._httpd is not None:
            try:
                self._httpd.shutdown()
                self._httpd.server_close()
            except Exception:
                pass
            self._httpd = None
        self._thread = None


# ════════════════════════════════════════════════════════════════════════════
# 2. 离线磁盘执行器（桌面端未开时直接读写地图工程目录）
# ════════════════════════════════════════════════════════════════════════════

def _search_offline_catalog(cfg: StudioConfig, kind: str, q: str, limit: int = 50) -> Dict[str, Any]:
    ql = (q or "").strip().lower()
    lim = max(1, min(200, int(limit or 50)))
    k = (kind or "doodad").strip().lower()
    items: List[Dict[str, Any]] = []

    if k == "tile":
        w3e_p = cfg.map_lni_dir / "map" / "war3map.w3e"
        if w3e_p.is_file():
            w3e = load_w3e(w3e_p)
            for idx, code in enumerate(w3e.ground_tiles):
                lbl, rgb = tile_label_and_rgb(code, idx)
                if ql and ql not in code.lower() and ql not in lbl.lower():
                    continue
                items.append({"index": idx, "code": code, "label": lbl, "rgb": list(rgb)})
        return {"ok": True, "kind": "tile", "total": len(items), "items": items[:lim]}

    cats = ("doodad", "destructable") if k in ("doodad", "destructable", "all_doodad") else ("unit",)
    seen: set[str] = set()
    # 先收地图自定义物编，再收 1.27a 汉化原版基表
    if cfg.project_dir and cfg.map_name:
        for cat in cats:
            for e in load_map_objects(cfg.map_lni_dir, cat):
                base = load_base_templates(cfg.tools_path, cat)
                nm = e.display_name(base)
                if ql and ql not in e.obj_id.lower() and ql not in nm.lower():
                    continue
                if e.obj_id not in seen:
                    seen.add(e.obj_id)
                    items.append({"id": e.obj_id, "name": nm, "kind": cat, "custom": True})
    for cat in cats:
        base = load_base_templates(cfg.tools_path, cat)
        for tid, props in sorted(base.items()):
            if tid in seen:
                continue
            nm = str(props.get("name") or props.get("editorname") or tid).strip()
            suf = str(props.get("editorsuffix") or "").strip()
            if suf and suf not in nm:
                nm = f"{nm} {suf}"
            if ql and ql not in tid.lower() and ql not in nm.lower():
                continue
            seen.add(tid)
            items.append({"id": tid, "name": nm, "kind": cat, "custom": False, "category": props.get("category", "")})
            if len(items) >= lim:
                break
        if len(items) >= lim:
            break
    return {"ok": True, "kind": k, "total": len(items), "items": items[:lim]}


def execute_offline_terrain_action(cfg: StudioConfig, action: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """当桌面端 AI 联动未开启时，直接在磁盘上执行地形检查、审计、俯视渲染与批量修改。"""
    if action == "health":
        w3e_p = cfg.map_lni_dir / "map" / "war3map.w3e" if (cfg.project_dir and cfg.map_name) else None
        return {
            "ok": True,
            "mode": "offline_disk",
            "version": __version__,
            "project_dir": cfg.project_dir,
            "map_name": cfg.map_name,
            "loaded": bool(w3e_p and w3e_p.is_file()),
        }
    if action == "catalog":
        return _search_offline_catalog(
            cfg,
            str(payload.get("kind", "doodad")),
            str(payload.get("q", "")),
            int(payload.get("limit", 50)),
        )
    if action in ("undo", "redo", "camera"):
        return {
            "ok": False,
            "mode": "offline_disk",
            "error": f"操作 {action} 需要打开 PY作图小助手 地形编辑器并开启「🤖 AI联动」实时桥接。",
        }

    if not (cfg.project_dir and cfg.map_name):
        return {"ok": False, "error": "未指定项目目录或地图名（请传入 --project / --map 或在桌面端打开项目）。"}
    map_dir = cfg.map_lni_dir / "map"
    w3e_p = map_dir / "war3map.w3e"
    if not w3e_p.is_file():
        return {"ok": False, "error": f"未找到地图地形文件：{w3e_p}（请先解包地图）。"}

    w3e = load_w3e(w3e_p)
    wpm_p = map_dir / "war3map.wpm"
    if wpm_p.is_file():
        w3e.load_wpm_overrides(wpm_p)
    units = load_units_doo(map_dir / "war3mapUnits.doo")
    doodads = load_doodads_doo(map_dir / "war3map.doo")
    regions = load_w3r(map_dir / "war3map.w3r")

    unit_base = load_base_templates(cfg.tools_path, "unit")
    dood_base = {**load_base_templates(cfg.tools_path, "doodad"), **load_base_templates(cfg.tools_path, "destructable")}
    uname = {k: str(v.get("name", k)) for k, v in unit_base.items()}
    dname = {k: str(v.get("name", k)) for k, v in dood_base.items()}

    if action == "scene":
        grid_n = int(payload.get("grid", 16) or 16)
        data = inspect_scene(w3e, units, doodads, regions, uname, dname, coarse_grid=grid_n)
        data["ok"] = True
        data["mode"] = "offline_disk"
        return data

    if action == "audit":
        data = audit_pathing(w3e, units, doodads, regions)
        data["ok"] = True
        data["mode"] = "offline_disk"
        return data

    if action == "snapshot":
        out_raw = str(payload.get("out_path") or "").strip()
        if out_raw:
            out_p = Path(out_raw)
        else:
            out_p = Path(tempfile.gettempdir()) / f"war3py_terrain_topdown_{int(time.time() * 1000)}.png"
        show_path = str(payload.get("pathing_overlay", "off")).lower() not in ("", "off", "0", "false")
        render_topdown_map_png(w3e, units, doodads, regions, out_p, show_pathing=show_path)
        return {
            "ok": True,
            "mode": "offline_disk",
            "topdown_path": str(out_p),
            "note": "离线模式已渲染高清俯视战略图；若需 3D 实机视口截图请在小助手地形页开启「🤖 AI联动」。",
        }

    if action == "ops":
        ops = payload.get("ops") or []
        dmeta = {k: {"num_var": str(v.get("numvar", 1))} for k, v in dood_base.items()}
        rep = apply_terrain_ai_ops(w3e, units, doodads, regions, ops, unit_name_map=uname, doodad_meta_map=dmeta)
        dirty = rep.get("dirty") or {}
        if dirty.get("terrain"):
            save_w3e(w3e_p, w3e, also_update_wpm=True)
        if dirty.get("units"):
            save_units_doo(map_dir / "war3mapUnits.doo", units)
            sync_war3map_j_units(cfg.map_lni_dir, units)
            export_placed_units_json(cfg.project_path, cfg.map_name, units)
        if dirty.get("doodads"):
            save_doodads_doo(map_dir / "war3map.doo", doodads)
        if dirty.get("regions"):
            save_w3r(map_dir / "war3map.w3r", regions)
            export_regions_json(cfg.project_path, cfg.map_name, regions)
        rep["mode"] = "offline_disk"
        rep["saved"] = True
        return rep

    if action == "save":
        return {"ok": True, "mode": "offline_disk", "saved": True}

    return {"ok": False, "error": f"不支持的动作: {action}"}


# ════════════════════════════════════════════════════════════════════════════
# 3. 统一调度客户端（优先连实时 GUI 15680，未开时自动回退离线改盘）
# ════════════════════════════════════════════════════════════════════════════

def _http_call(port: int, method: str, path: str, payload: Optional[Dict[str, Any]] = None, timeout: float = 20.0) -> Optional[Dict[str, Any]]:
    url = f"http://127.0.0.1:{int(port)}{path}"
    data = None
    headers = {"Accept": "application/json"}
    if method == "POST":
        data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8"))
        except Exception:
            return {"ok": False, "error": f"HTTP {e.code}: {e.reason}"}
    except Exception:
        return None


def call_terrain_ai(
    cfg: StudioConfig,
    action: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    port: int = DEFAULT_TERRAIN_AI_PORT,
    offline_only: bool = False,
) -> Dict[str, Any]:
    """统一入口：优先连接运行中的小助手实时桥接，若未开启则无缝回退到离线磁盘模式。"""
    p = dict(payload or {})
    if not offline_only:
        live_ok = _http_call(port, "GET", "/health", timeout=0.6)
        if isinstance(live_ok, dict) and live_ok.get("ok"):
            if action == "health":
                live_ok.setdefault("mode", "live_gui")
                return live_ok
            if action == "scene":
                q = urllib.parse.urlencode({"grid": int(p.get("grid", 16) or 16)})
                res = _http_call(port, "GET", f"/scene?{q}")
            elif action == "catalog":
                q = urllib.parse.urlencode({
                    "kind": str(p.get("kind", "doodad")),
                    "q": str(p.get("q", "")),
                    "limit": int(p.get("limit", 50) or 50),
                })
                res = _http_call(port, "GET", f"/catalog?{q}")
            elif action == "audit":
                res = _http_call(port, "GET", "/audit")
            else:
                res = _http_call(port, "POST", f"/{action}", p, timeout=60.0)
            if isinstance(res, dict):
                res.setdefault("mode", "live_gui")
                return res
    return execute_offline_terrain_action(cfg, action, p)


# ════════════════════════════════════════════════════════════════════════════
# 4. 标准 MCP stdio Server（JSON-RPC 2.0，零外部依赖）
# ════════════════════════════════════════════════════════════════════════════

MCP_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "terrain_get_status",
        "description": "检查 PY作图小助手地形编辑器 AI 联动状态（实时 3D 视口模式或离线磁盘模式）、当前项目目录与地图尺寸。",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "terrain_inspect_scene",
        "description": "获取当前地图完整结构化摘要：地图尺寸、世界坐标范围、可用地表纹理列表与索引、高度/悬崖/水域/通行率统计、出生点/单位/装饰物/区域清单以及粗粒度 ASCII 地形格局图。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "grid": {"type": "integer", "description": "粗粒度 ASCII 地形图边长（4~48，默认 16）", "default": 16},
            },
        },
    },
    {
        "name": "terrain_search_catalog",
        "description": "按中文名或 4 字符 ID 搜索当前项目与魔兽 1.27a 全部汉化装饰物/可破坏物、单位或地表纹理，避免猜错 4 字符 ID。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["doodad", "unit", "tile"], "default": "doodad"},
                "q": {"type": "string", "description": "搜索关键词（如 树木 / 城门 / 篝火 / 圣骑士 / 草地）", "default": ""},
                "limit": {"type": "integer", "default": 40},
            },
        },
    },
    {
        "name": "terrain_audit_pathing",
        "description": "对地图执行真实 WPM 通行连通性 BFS 审计：检测连通岛屿数、各出生点是否互通、是否有单位/出生点卡死在不可行走/深水/悬崖区。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "terrain_capture_snapshot",
        "description": "截取地形视觉验收图：mode='both' 同时生成实时 3D OpenGL 视口截图与带坐标网格/区域/出生点标注的高清俯视战略图 PNG，返回本地 PNG 路径供多模态 AI 看图检查。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["both", "3d", "topdown"], "default": "both"},
                "pathing_overlay": {
                    "type": "string",
                    "enum": ["off", "basic", "wpm_fine", "buildable", "walk_only", "fly_only", "water_nav", "slope_heat"],
                    "default": "off",
                },
                "out_path": {"type": "string", "description": "可选：指定输出 PNG 路径（留空自动写入临时目录）"},
            },
        },
    },
    {
        "name": "terrain_apply_ops",
        "description": (
            "在一次可 Ctrl+Z 一键撤销的事务中批量执行地形 AI 指令。支持 op 类型："
            "sculpt_height(mode=raise/lower/flatten/smooth/noise), paint_texture(tile, shape=circle/rect/polyline/border), "
            "paint_cliff(layer/delta), carve_ramp, paint_water(mode=shallow/deep/none), paint_blight_or_boundary, "
            "generate_macro_terrain(preset=river_valley/mountain_ring/arena_symmetric/islands/four_corners_melee), "
            "place_doodads, scatter_doodads, place_doodads_along_path, "
            f"place_scene_preset(preset={'/'.join(SCENE_PRESETS.keys())}), clear_doodads, mirror_scene(mode=mirror_x/mirror_y/rot_180/quad), "
            "place_units(items 或 formation=grid/ring/line), clear_units, upsert_regions, delete_regions, "
            f"paint_wpm_pathing(flag={'/'.join(sorted(set(WPM_FLAG_ALIASES.keys())))}), auto_fix_pathing(connect_spawns=true)。"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ops": {"type": "array", "items": {"type": "object"}, "description": "要按顺序执行的地形操作列表"},
                "label": {"type": "string", "description": "本次操作说明（显示在地编日志与历史记录中）", "default": "AI 批量地形操作"},
                "auto_save": {"type": "boolean", "description": "执行后是否自动落盘保存（默认 true）", "default": True},
            },
            "required": ["ops"],
        },
    },
    {
        "name": "terrain_set_camera",
        "description": "移动小助手实时 3D 地形编辑器镜头到指定世界坐标/俯仰角/距离，便于随后用 terrain_capture_snapshot 局部看图验收。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "x": {"type": "number", "description": "目标世界 X 坐标"},
                "y": {"type": "number", "description": "目标世界 Y 坐标"},
                "distance": {"type": "number", "description": "镜头距离（默认 1650，越大俯视范围越广）"},
                "yaw_deg": {"type": "number", "description": "水平偏航角（默认 90 朝北）"},
                "pitch_deg": {"type": "number", "description": "俯视角（20~85，越大越接近顶视）"},
            },
        },
    },
    {
        "name": "terrain_undo",
        "description": "撤销实时地形编辑器中的上一步 AI（或手动）操作。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "terrain_redo",
        "description": "重做实时地形编辑器中已撤销的操作。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "terrain_save",
        "description": "将实时地形编辑器中的当前地形、单位、装饰物与区域保存到磁盘。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "terrain_design_schema",
        "description": "获取声明式「AI 地形设计器 (*.terrain.json)」的高层语义协议：返回可用生态主题、对称模式、分区角色、通道类型、内置模板与项目保存目录。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "terrain_design_create_template",
        "description": "从 6 套专业多类型模板快速生成一份可编辑的 src/terrain_designs/<id>.terrain.json 设计稿（在 PY作图小助手「🧠 AI 地形设计器」中可直接预览与审批）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "template": {
                    "type": "string",
                    "enum": [
                        "defense_citadel", "moba_3lane_sym", "rpg_world_adventure", "arena_4p_sym",
                        "tower_defense_maze", "archipelago_islands", "hero_siege_lanes",
                        "dungeon_raid_boss", "rts_melee_2v2", "blank_semantic",
                    ],
                    "default": "defense_citadel",
                },
                "design_id": {"type": "string", "default": "ai_terrain_plan"},
                "name": {"type": "string", "default": "AI 语义地形方案"},
                "theme": {"type": "string", "description": "可选：覆盖生态主题"},
            },
        },
    },
    {
        "name": "terrain_design_compile",
        "description": "编译声明式 *.terrain.json 设计稿（支持传 design_file 或内联 design 对象），输出 0~100 质检评分报告与高清预览 PNG（默认 dry_run=true 仅预览不覆盖原图，apply_to_map=true 时自动存回滚快照并写入地图）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string", "description": "可选：.terrain.json 文件路径"},
                "design": {"type": "object", "description": "可选：内联声明式地形 JSON 对象"},
                "preview_mode": {"type": "string", "enum": ["terrain", "pathing", "elevation", "tactical"], "default": "terrain"},
                "preview_out": {"type": "string", "description": "可选：预览 PNG 输出路径"},
                "save_design": {"type": "boolean", "default": True, "description": "是否将内联 design 保存到 src/terrain_designs/"},
                "apply_to_map": {"type": "boolean", "default": False, "description": "是否正式写入 Lni 地图（自动备份回滚快照）"},
            },
        },
    },
    {
        "name": "terrain_design_from_prompt",
        "description": "根据一句中文或英文自然语言描述秒级生成高分声明式 *.terrain.json 草案，并可立即编译预览或保存到项目 src/terrain_designs/。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "自然语言地形描述，如「对称雪地MOBA，中间河道，四角野区，中央巨石阵」"},
                "design_id": {"type": "string", "description": "可选：方案 ID"},
                "seed": {"type": "integer", "description": "可选：随机种子"},
                "auto_fix": {"type": "boolean", "default": True},
                "save_design": {"type": "boolean", "default": True},
                "preview_out": {"type": "string", "description": "可选：预览 PNG 输出路径"},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "terrain_design_autofix",
        "description": "对现有 *.terrain.json 或内联 design 执行智能一键修复：自动为断联分区补全道路/过河浅滩、开启自动铺坡与道路清障、补齐出生点与高差层次。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string", "description": "可选：.terrain.json 文件路径"},
                "design": {"type": "object", "description": "可选：内联声明式地形 JSON 对象"},
                "save_design": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "terrain_design_inspect_pack",
        "description": "一键编译声明式地形并导出多视角视觉质检包（01_terrain.png / 02_pathing.png / 03_elevation.png / quality_report.json / design.terrain.json），供外部多模态 AI 全面审图。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string", "description": "可选：.terrain.json 文件路径"},
                "design": {"type": "object", "description": "可选：内联声明式地形 JSON 对象"},
                "out_dir": {"type": "string", "description": "可选：质检包输出目录"},
                "size": {"type": "integer", "default": 768, "description": "导出 PNG 分辨率（默认 768）"},
            },
        },
    },
    {
        "name": "terrain_design_rollback",
        "description": "查看当前地图 Lni 目录的所有历史地形回滚快照（list_only=true），或一键原子回滚到指定 snapshot_id（空则恢复最近一次）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "list_only": {"type": "boolean", "default": False},
                "snapshot_id": {"type": "string", "default": ""},
            },
        },
    },
    {
        "name": "terrain_design_auto_roads",
        "description": "使用 Kruskal 最小生成树 (MST) + 战略迂回环路，为设计稿中的全部陆地分区一键自动合成连通道路网。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string"},
                "design": {"type": "object"},
                "add_loops": {"type": "boolean", "default": True},
                "replace_existing_roads": {"type": "boolean", "default": False},
                "save_design": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "terrain_design_variants",
        "description": "批量生成多套不同种子/地质风貌/生态主题的候选地形变体，按 0~100 质检评分择优排序返回。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string"},
                "design": {"type": "object"},
                "count": {"type": "integer", "default": 4},
                "vary_style": {"type": "boolean", "default": True},
                "vary_theme": {"type": "boolean", "default": False},
            },
        },
    },
    {
        "name": "terrain_design_extract_from_map",
        "description": "逆向分析当前项目的真实魔兽3地图（w3e / doo / Units.doo / w3r），自动提取为高层声明式 *.terrain.json 方案。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_id": {"type": "string", "default": "extracted_map"},
                "save_design": {"type": "boolean", "default": True},
                "auto_roads": {"type": "boolean", "default": True},
            },
        },
    },
    {
        "name": "terrain_design_patch",
        "description": "对现有 *.terrain.json 或内联 design 执行自然语言增量微调（如「换成雪地」「东北加个Boss」「开启暴雪」「道路禁造」「自动连路」），不破坏原有布局。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string"},
                "design": {"type": "object"},
                "instruction": {"type": "string", "description": "中文或英文增量微调指令"},
                "auto_fix": {"type": "boolean", "default": True},
                "save_design": {"type": "boolean", "default": True},
            },
            "required": ["instruction"],
        },
    },
    {
        "name": "terrain_design_diff",
        "description": "对比两份声明式 *.terrain.json 方案（支持传文件路径或内联对象），输出结构化语义差异报告。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_a_file": {"type": "string"},
                "design_b_file": {"type": "string"},
                "design_a": {"type": "object"},
                "design_b": {"type": "object"},
            },
        },
    },
    {
        "name": "terrain_design_export_py",
        "description": "将声明式地形编译后的所有分区坐标、边界矩形、巡逻路点与出生点导出为可直接 import 的 War3Py 关卡坐标脚手架 (.py)。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "design_file": {"type": "string"},
                "design": {"type": "object"},
                "out_py": {"type": "string", "description": "可选：输出 .py 路径，默认写入 src/trigger/terrain_layout_<id>.py"},
            },
        },
    },
]


def _has_ai_terrain_module() -> bool:
    import importlib.util

    try:
        return importlib.util.find_spec("war3py_studio.ai_terrain") is not None
    except Exception:
        return False


def _handle_semantic_design_tool(cfg: StudioConfig, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    try:
        from ..ai_terrain import (
            BIOME_THEMES,
            BUILTIN_TERRAIN_TEMPLATES,
            CORRIDOR_KIND_META,
            LINING_OPTIONS,
            PRESET_LABELS,
            SYMMETRY_MODES,
            TERRAIN_STYLES,
            WAR3_WEATHER_PRESETS,
            ZONE_ROLE_META,
            apply_compiled_to_map_dir,
            auto_optimize_terrain_design,
            compile_terrain_design,
            create_terrain_template,
            diff_terrain_designs,
            export_inspection_package,
            export_level_logic_scaffold,
            extract_design_from_map,
            generate_design_from_prompt,
            generate_design_variants,
            list_rollback_snapshots,
            load_map_base_context,
            load_terrain_design_file,
            patch_design_from_instruction,
            render_design_preview_image,
            resolve_terrain_designs_dir,
            rollback_map_snapshot,
            sanitize_design_id,
            save_terrain_design_file,
            synthesize_road_network,
        )
    except ImportError:
        return {"ok": False, "error": "AI 地形设计器模块当前处于静默封存状态，未包含在当前发布包中。"}

    proj = Path(cfg.project_path) if cfg.project_path else None
    designs_dir = resolve_terrain_designs_dir(proj) if proj is not None else None
    lni_dir = Path(cfg.map_lni_dir) if (cfg.map_lni_dir and Path(cfg.map_lni_dir).is_dir()) else None

    def _load_doc_from_args(save_if_inline: bool = True) -> Tuple[Optional[Dict[str, Any]], str, Optional[str]]:
        dfile_str = str(args.get("design_file") or "").strip()
        if isinstance(args.get("design"), dict):
            d_obj = args["design"]
            if save_if_inline and bool(args.get("save_design", True)) and designs_dir is not None:
                did = sanitize_design_id(str(d_obj.get("id") or "ai_terrain_plan"))
                out_f = Path(dfile_str) if dfile_str else (designs_dir / f"{did}.terrain.json")
                d_obj = save_terrain_design_file(out_f, d_obj)
                dfile_str = str(out_f)
            return d_obj, dfile_str, None
        if dfile_str:
            p = Path(dfile_str)
            if not p.is_file() and designs_dir is not None:
                cand = designs_dir / (dfile_str if dfile_str.endswith(".terrain.json") else f"{dfile_str}.terrain.json")
                if cand.is_file():
                    p = cand
            if not p.is_file():
                return None, dfile_str, f"找不到地形设计文件: {dfile_str}"
            return load_terrain_design_file(p), str(p), None
        return None, "", "请提供 design_file 或 design JSON 对象"

    if name == "terrain_design_schema":
        return {
            "ok": True,
            "designs_dir": str(designs_dir) if designs_dir is not None else "",
            "themes": {k: v["name"] for k, v in BIOME_THEMES.items()},
            "symmetry_modes": SYMMETRY_MODES,
            "terrain_styles": TERRAIN_STYLES,
            "weather_presets": WAR3_WEATHER_PRESETS,
            "zone_roles": {k: v["label"] for k, v in ZONE_ROLE_META.items()},
            "corridor_kinds": {k: v["label"] for k, v in CORRIDOR_KIND_META.items()},
            "presets": PRESET_LABELS,
            "linings": LINING_OPTIONS,
            "templates": BUILTIN_TERRAIN_TEMPLATES,
        }

    if name == "terrain_design_create_template":
        tpl = str(args.get("template") or "defense_citadel")
        did = sanitize_design_id(str(args.get("design_id") or "ai_terrain_plan"))
        dname = str(args.get("name") or did)
        doc = create_terrain_template(tpl, did, dname)
        if args.get("theme") in BIOME_THEMES:
            doc["theme"] = str(args["theme"])
        saved_path = ""
        if designs_dir is not None:
            out_f = designs_dir / f"{did}.terrain.json"
            doc = save_terrain_design_file(out_f, doc)
            saved_path = str(out_f)
        return {"ok": True, "design_file": saved_path, "design": doc}

    if name == "terrain_design_compile":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=True)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}

        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        compiled = compile_terrain_design(
            doc,
            base_w3e=base_w3e,
            existing_doodads=ex_d,
            existing_units=ex_u,
            existing_regions=ex_r,
        )

        pmode = str(args.get("preview_mode") or "terrain")
        out_png_str = str(args.get("preview_out") or "").strip()
        out_png = Path(out_png_str) if out_png_str else (Path(tempfile.gettempdir()) / f"ai_terrain_{compiled.doc['id']}_{pmode}.png")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        render_design_preview_image(compiled, mode=pmode, size=640, draw_overlays=True).save(out_png, format="PNG")

        applied = False
        snap_id = ""
        if bool(args.get("apply_to_map", False)):
            if lni_dir is None:
                return {"ok": False, "error": "未找到 Lni 地图目录，无法写入地图。", "report": compiled.report.to_dict()}
            res_ap = apply_compiled_to_map_dir(compiled, lni_dir, project_root=proj, backup_for_rollback=True)
            applied = True
            snap_id = str(res_ap.get("snapshot_id") or "")

        return {
            "ok": True,
            "design_file": dfile_str,
            "preview_png": str(out_png),
            "applied_to_map": applied,
            "snapshot_id": snap_id,
            "report": compiled.report.to_dict(),
        }

    if name == "terrain_design_from_prompt":
        prompt = str(args.get("prompt") or "").strip()
        if not prompt:
            return {"ok": False, "error": "prompt 不能为空"}
        seed_arg = int(args["seed"]) if args.get("seed") is not None else None
        doc, notes = generate_design_from_prompt(
            prompt,
            design_id=str(args.get("design_id") or ""),
            seed=seed_arg,
            auto_fix=bool(args.get("auto_fix", True)),
        )
        saved_path = ""
        if bool(args.get("save_design", True)) and designs_dir is not None:
            out_f = designs_dir / f"{doc['id']}.terrain.json"
            doc = save_terrain_design_file(out_f, doc)
            saved_path = str(out_f)
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        compiled = compile_terrain_design(doc, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        out_png_str = str(args.get("preview_out") or "").strip()
        out_png = Path(out_png_str) if out_png_str else (Path(tempfile.gettempdir()) / f"ai_terrain_{doc['id']}_terrain.png")
        out_png.parent.mkdir(parents=True, exist_ok=True)
        render_design_preview_image(compiled, mode="terrain", size=640, draw_overlays=True).save(out_png, format="PNG")
        return {
            "ok": True,
            "design_file": saved_path,
            "preview_png": str(out_png),
            "notes": notes,
            "design": doc,
            "report": compiled.report.to_dict(),
        }

    if name == "terrain_design_autofix":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        base_w3e, _ex_d, _ex_u, _ex_r = load_map_base_context(lni_dir)
        fixed, before_rep, after_rep, actions = auto_optimize_terrain_design(doc, base_w3e=base_w3e)
        if bool(args.get("save_design", True)):
            target_p = Path(dfile_str) if dfile_str else ((designs_dir / f"{fixed['id']}.terrain.json") if designs_dir is not None else None)
            if target_p is not None:
                fixed = save_terrain_design_file(target_p, fixed)
                dfile_str = str(target_p)
        return {
            "ok": True,
            "design_file": dfile_str,
            "before_score": before_rep.score,
            "before_grade": before_rep.grade,
            "after_score": after_rep.score,
            "after_grade": after_rep.grade,
            "actions": actions,
            "report": after_rep.to_dict(),
        }

    if name == "terrain_design_inspect_pack":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        compiled = compile_terrain_design(doc, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        out_dir_str = str(args.get("out_dir") or "").strip()
        out_dir = Path(out_dir_str) if out_dir_str else (Path(tempfile.gettempdir()) / f"ai_terrain_pack_{compiled.doc['id']}")
        sz = max(256, min(2048, int(args.get("size", 768))))
        files = export_inspection_package(compiled, out_dir, size=sz)
        return {
            "ok": True,
            "design_file": dfile_str,
            "files": files,
            "report": compiled.report.to_dict(),
        }

    if name == "terrain_design_rollback":
        if lni_dir is None:
            return {"ok": False, "error": "未找到 Lni 地图目录。"}
        snaps = list_rollback_snapshots(lni_dir)
        if bool(args.get("list_only", False)):
            return {"ok": True, "snapshots": snaps}
        snap_id = str(args.get("snapshot_id") or "").strip()
        ok, msg = rollback_map_snapshot(lni_dir, snapshot_id=snap_id, project_root=proj)
        return {"ok": ok, "message": msg, "snapshots": snaps}

    if name == "terrain_design_auto_roads":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        new_doc, notes = synthesize_road_network(
            doc,
            add_loops=bool(args.get("add_loops", True)),
            replace_existing_roads=bool(args.get("replace_existing_roads", False)),
        )
        if bool(args.get("save_design", True)):
            target_p = Path(dfile_str) if dfile_str else ((designs_dir / f"{new_doc['id']}.terrain.json") if designs_dir is not None else None)
            if target_p is not None:
                new_doc = save_terrain_design_file(target_p, new_doc)
                dfile_str = str(target_p)
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        comp = compile_terrain_design(new_doc, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        return {"ok": True, "design_file": dfile_str, "notes": notes, "report": comp.report.to_dict()}

    if name == "terrain_design_variants":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        variants = generate_design_variants(
            doc,
            count=int(args.get("count", 4)),
            vary_style=bool(args.get("vary_style", True)),
            vary_theme=bool(args.get("vary_theme", False)),
            base_w3e=base_w3e,
            existing_doodads=ex_d,
            existing_units=ex_u,
            existing_regions=ex_r,
        )
        return {
            "ok": True,
            "design_file": dfile_str,
            "variants": [
                {
                    "rank": idx + 1,
                    "seed": v.doc["macro"]["seed"],
                    "theme": v.doc["theme"],
                    "terrain_style": v.doc["macro"]["terrain_style"],
                    "score": v.report.score,
                    "grade": v.report.grade,
                    "stats": v.report.stats,
                }
                for idx, v in enumerate(variants)
            ],
        }

    if name == "terrain_design_extract_from_map":
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        if base_w3e is None:
            return {"ok": False, "error": "未找到可提取的 Lni 地图 war3map.w3e 文件。"}
        did = sanitize_design_id(str(args.get("design_id") or "extracted_map"))
        doc, notes = extract_design_from_map(
            base_w3e,
            doodads=ex_d,
            units=ex_u,
            regions=ex_r,
            design_id=did,
            auto_roads=bool(args.get("auto_roads", True)),
        )
        saved_path = ""
        if bool(args.get("save_design", True)) and designs_dir is not None:
            out_f = designs_dir / f"{did}.terrain.json"
            doc = save_terrain_design_file(out_f, doc)
            saved_path = str(out_f)
        return {"ok": True, "design_file": saved_path, "notes": notes, "design": doc}

    if name == "terrain_design_patch":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        instr = str(args.get("instruction") or "").strip()
        if not instr:
            return {"ok": False, "error": "instruction 不能为空"}
        patched, notes = patch_design_from_instruction(doc, instr, auto_fix=bool(args.get("auto_fix", True)))
        if bool(args.get("save_design", True)):
            target_p = Path(dfile_str) if dfile_str else ((designs_dir / f"{patched['id']}.terrain.json") if designs_dir is not None else None)
            if target_p is not None:
                patched = save_terrain_design_file(target_p, patched)
                dfile_str = str(target_p)
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        comp = compile_terrain_design(patched, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        return {"ok": True, "design_file": dfile_str, "notes": notes, "design": patched, "report": comp.report.to_dict()}

    if name == "terrain_design_diff":
        doc_a = args.get("design_a") if isinstance(args.get("design_a"), dict) else None
        doc_b = args.get("design_b") if isinstance(args.get("design_b"), dict) else None
        if doc_a is None and args.get("design_a_file"):
            pa = Path(str(args["design_a_file"]))
            if pa.is_file():
                doc_a = load_terrain_design_file(pa)
        if doc_b is None and args.get("design_b_file"):
            pb = Path(str(args["design_b_file"]))
            if pb.is_file():
                doc_b = load_terrain_design_file(pb)
        if doc_a is None or doc_b is None:
            return {"ok": False, "error": "请提供两份有效的 design_a / design_b 或对应文件路径"}
        return {"ok": True, "diff": diff_terrain_designs(doc_a, doc_b)}

    if name == "terrain_design_export_py":
        doc, dfile_str, err = _load_doc_from_args(save_if_inline=False)
        if err or doc is None:
            return {"ok": False, "error": err or "无效设计稿"}
        base_w3e, ex_d, ex_u, ex_r = load_map_base_context(lni_dir)
        comp = compile_terrain_design(doc, base_w3e=base_w3e, existing_doodads=ex_d, existing_units=ex_u, existing_regions=ex_r)
        out_py_str = str(args.get("out_py") or "").strip()
        if out_py_str:
            out_py = Path(out_py_str)
        elif proj is not None:
            out_py = proj / "src" / "trigger" / f"terrain_layout_{comp.doc['id']}.py"
        else:
            out_py = Path(tempfile.gettempdir()) / f"terrain_layout_{comp.doc['id']}.py"
        code = export_level_logic_scaffold(comp, out_py)
        return {"ok": True, "design_file": dfile_str, "out_py": str(out_py), "bytes": len(code.encode("utf-8")), "zones": len(comp.expanded_zones)}

    return {"ok": False, "error": f"未知语义设计工具: {name}"}


def _dispatch_mcp_tool(cfg: StudioConfig, port: int, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    if name in (
        "terrain_design_schema",
        "terrain_design_create_template",
        "terrain_design_compile",
        "terrain_design_from_prompt",
        "terrain_design_autofix",
        "terrain_design_inspect_pack",
        "terrain_design_rollback",
        "terrain_design_auto_roads",
        "terrain_design_variants",
        "terrain_design_extract_from_map",
        "terrain_design_patch",
        "terrain_design_diff",
        "terrain_design_export_py",
    ):
        return _handle_semantic_design_tool(cfg, name, args or {})
    tool_map = {
        "terrain_get_status": "health",
        "terrain_inspect_scene": "scene",
        "terrain_search_catalog": "catalog",
        "terrain_audit_pathing": "audit",
        "terrain_capture_snapshot": "snapshot",
        "terrain_apply_ops": "ops",
        "terrain_set_camera": "camera",
        "terrain_undo": "undo",
        "terrain_redo": "redo",
        "terrain_save": "save",
    }
    action = tool_map.get(name)
    if not action:
        return {"ok": False, "error": f"未知 MCP 工具: {name}"}
    return call_terrain_ai(cfg, action, args or {}, port=port)


def _read_mcp_message(stdin_buf) -> Tuple[Optional[Dict[str, Any]], bool]:
    """同时兼容标准 LSP Content-Length 帧与换行分隔 JSON-RPC，返回 (msg, use_content_length)。"""
    while True:
        line = stdin_buf.readline()
        if not line:
            return None, False
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(b"{"):
            return json.loads(stripped.decode("utf-8")), False
        # Content-Length 头部
        headers: Dict[str, str] = {}
        cur = line
        while cur and cur.strip():
            dec = cur.decode("ascii", errors="ignore")
            if ":" in dec:
                hk, hv = dec.split(":", 1)
                headers[hk.strip().lower()] = hv.strip()
            cur = stdin_buf.readline()
        clen = int(headers.get("content-length", "0") or "0")
        if clen <= 0:
            continue
        body = stdin_buf.read(clen)
        if not body:
            return None, True
        return json.loads(body.decode("utf-8")), True


def _write_mcp_message(stdout_buf, msg: Dict[str, Any], use_content_length: bool) -> None:
    raw = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    if use_content_length:
        header = f"Content-Length: {len(raw)}\r\n\r\n".encode("ascii")
        stdout_buf.write(header + raw)
    else:
        stdout_buf.write(raw + b"\n")
    stdout_buf.flush()


def handle_mcp_request(cfg: StudioConfig, port: int, req: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """处理单条 MCP JSON-RPC 2.0 请求（纯函数，便于直接单元测试）。"""
    method = str(req.get("method") or "")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": str(params.get("protocolVersion") or "2024-11-05"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "war3py-terrain-mcp", "version": __version__},
            },
        }
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        tools = MCP_TOOLS if _has_ai_terrain_module() else [t for t in MCP_TOOLS if not str(t.get("name", "")).startswith("terrain_design_")]
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}}
    if method == "tools/call":
        tname = str(params.get("name") or "")
        targs = params.get("arguments") or {}
        res = _dispatch_mcp_tool(cfg, port, tname, targs if isinstance(targs, dict) else {})
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}],
                "isError": not bool(res.get("ok", True)),
            },
        }
    if req_id is None:
        return None
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def run_terrain_mcp_stdio(cfg: StudioConfig, port: int = DEFAULT_TERRAIN_AI_PORT) -> int:
    """启动标准 MCP stdio 服务器循环，供 Antigravity / Cursor / Claude Code / Codex 直连。"""
    stdin_buf = sys.stdin.buffer
    stdout_buf = sys.stdout.buffer
    while True:
        try:
            req, use_cl = _read_mcp_message(stdin_buf)
        except Exception as exc:
            _write_mcp_message(
                stdout_buf,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                False,
            )
            continue
        if req is None:
            break
        resp = handle_mcp_request(cfg, port, req)
        if resp is not None:
            _write_mcp_message(stdout_buf, resp, use_cl)
    return 0


def build_mcp_config_snippet(port: int = DEFAULT_TERRAIN_AI_PORT, project_dir: str = "", map_name: str = "") -> str:
    """生成可直接粘贴进 Cursor / Claude Code / Antigravity / Codex 的 MCP Server JSON 配置。"""
    if getattr(sys, "frozen", False):
        cmd = str(Path(sys.executable).resolve())
        args: List[str] = []
    else:
        cmd = str(Path(sys.executable).resolve())
        main_py = str((Path(__file__).resolve().parents[2] / "main.py").resolve())
        args = [main_py]
    if project_dir:
        args.extend(["--project", project_dir])
    if map_name:
        args.extend(["--map", map_name])
    args.extend(["terrain-mcp", "--port", str(int(port))])
    cfg = {
        "mcpServers": {
            "war3py-terrain": {
                "command": cmd,
                "args": args,
            }
        }
    }
    return json.dumps(cfg, ensure_ascii=False, indent=2)


def build_ai_prompt_guide(port: int = DEFAULT_TERRAIN_AI_PORT, project_dir: str = "", map_name: str = "") -> str:
    """生成一段可直接发给外部 AI 聊天窗口的联动说明（零 MCP 配置也能通过 HTTP/CLI 操控地编）。"""
    return (
        f"你现在已连接到正在运行的「PY作图小助手 3D 地形编辑器」本地 AI 联动桥接（http://127.0.0.1:{int(port)}）。\n"
        f"- 当前项目：{project_dir or '(当前已打开项目)'} | 地图：{map_name or '(当前地图)'}\n"
        f"- 建议工作流：\n"
        f"  1) GET http://127.0.0.1:{int(port)}/scene?grid=16 查看地图尺寸、地表纹理索引、坐标范围与当前格局；\n"
        f"  2) GET http://127.0.0.1:{int(port)}/catalog?kind=doodad&q=树 搜索真实 4 字符装饰物/单位 ID；\n"
        f"  3) POST http://127.0.0.1:{int(port)}/ops 传入 {{\"ops\": [...], \"label\": \"...\", \"auto_save\": true}} 实时批量修改地形/水体/悬崖/装饰物/单位/区域/通行（每次批量操作在地编内支持 Ctrl+Z 一键撤销）；\n"
        f"  4) POST http://127.0.0.1:{int(port)}/snapshot 传入 {{\"mode\": \"both\", \"pathing_overlay\": \"basic\"}} 获取实时 3D 视口截图与高清俯视战略图 PNG，并用 GET /audit 检查连通性与卡死单位。\n"
        f"  （若已配置 war3py-terrain MCP Server，直接调用 terrain_inspect_scene / terrain_search_catalog / terrain_apply_ops / terrain_capture_snapshot / terrain_audit_pathing 即可。）"
    )
