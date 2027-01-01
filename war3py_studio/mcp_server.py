"""Headless War3Py Studio MCP server. All integrations are lazy."""
from __future__ import annotations

import base64
import contextlib
import dataclasses
import json
import math
import os
from pathlib import Path, PureWindowsPath
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

NAME = "war3py-studio"
VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
DOMAINS = ("工作台、构建与实机性能", "物编与配表", "地形与 3D 视口", "场景光照、P3 与 HLSL",
           "动作、过场与特效工坊", "UI 设计器", "3D 模型、资产与 BC 烘焙")
HOSTS = ("localhost", "127.0.0.1", "::1")
STR = {"type": "string", "minLength": 1}
OBJ = {"type": "object"}
LIMIT = {"type": "integer", "minimum": 1, "maximum": 500}
LIVE = {"host": {**STR, "enum": list(HOSTS)},
        "timeout_sec": {"type": "number", "minimum": 0.2, "maximum": 30}}
MAP = {"map_name": STR}
FILE = {"path": {**STR, "description": "项目相对路径，含扩展名"}}
KIND = {**STR, "enum": ["unit", "ability", "item", "doodad", "destructable", "buff", "upgrade"]}
TOOLS = {}


def _register(domain, name, description, /, required="", **fields):
    schema = {"type": "object", "properties": {
        "project_dir": {**STR, "description": "本地项目根目录，默认使用 Studio 设置"},
        **fields}, "required": required.split(), "additionalProperties": False}
    if name not in ("scene_p6_primitives", "audio_layer_control"):
        name = "studio_" + name
    TOOLS[name] = dict(name=name, description=description, inputSchema=schema,
                       domain=DOMAINS[domain - 1], _meta={"domain": DOMAINS[domain - 1]})


_register(1, "workspace_info", "查看项目、地图和 SDK", **MAP)
_register(1, "pack_map", "解包或构建地图，bc_replace_source 仅 release 生效", "mode", **MAP,
          mode={**STR, "enum": ["lni", "obj", "slk", "dev", "release"]},
          bc_replace_source={"type": "boolean"})
_register(1, "sync_sdk", "同步当前引擎 SDK 到项目")
_register(1, "live_exec", "经本机 15679 查询状态或执行代码", **LIVE,
          action={**STR, "enum": ["ping", "status", "exec"]}, code=STR)
_register(2, "objects_query", "按类型和可选 ID 查询 objects/<kind>.json", "kind",
          kind=KIND, id=STR, limit=LIMIT)
_register(2, "objects_edit", "按 ID 新建或合并字段", "kind id fields", kind=KIND, id=STR, fields=OBJ)
_register(2, "tables_parse", "解析项目 tables 到 src/data")
_register(3, "terrain_inspect", "读取地形与放置物", **MAP)
_register(3, "terrain_edit", "离线保存地形操作，如 sculpt_height (mode, x, y, radius, delta) 或 place_units (items)", "ops", **MAP,
          ops={"type": "array", "items": OBJ, "minItems": 1, "maxItems": 1000})
_register(3, "terrain_audit", "审计通行性", **MAP)
_register(3, "terrain_render_topdown", "生成内联俯视 PNG", **MAP)
for domain, key, label in [(4, "scene", "assets/scenes/*.scene.json"),
                           (5, "timeline", "assets/timelines/*.unit_timeline.json"),
                           (6, "ui", "UI 布局 *.json")]:
    _register(domain, key + "_inspect", "读取 " + label, "path", **FILE)
    _register(domain, key + "_edit", "校验并整体保存 " + label, "path document", **FILE, document=OBJ)
_register(4, "shader_cook", "将项目 HLSL 编译为同名 MMRS", "path", **FILE)
_register(4, "scene_push", "将场景热推送到本机 15679", "path", **FILE, **LIVE)
_register(5, "vfx_catalog", "查询 MMRFX 特效库", query=STR, kind=STR, group=STR, limit=LIMIT)
_register(5, "vfx_author", "按预设或文档创作特效", preset=STR, doc=OBJ, id=STR, base_id=STR, patch=OBJ, settings=OBJ)
_register(5, "vfx_import_tsubunova", "导入项目内 TsubuNova PNG", "project_dir sheet_id_or_png",
          sheet_id_or_png=STR, name=STR)
_register(5, "vfx_render_sheet", "渲染特效预览图集", id=STR, doc=OBJ, mode=STR)
_register(5, "vfx_live_push", "热推送特效", id=STR, doc=OBJ, tag=STR, **LIVE)
_register(5, "vfx_capture_dx11", "捕获本机 DX11 帧", **LIVE)
_register(5, "vfx_install_project", "安装指定特效到项目", "project_dir id", id=STR)
_register(6, "ui_audit", "审计布局几何问题", "path", **FILE)
_register(7, "assets_list", "列举 assets 下的资产", limit=LIMIT)
_register(7, "assets_inspect", "读取 GLB 摘要或图片尺寸", "path", **FILE)
_register(7, "assets_import", "将项目内 GLB/FBX 导入 assets/models", "path", **FILE)
_register(7, "bc7_bake", "烘焙 assets 下 BC7/BC5/BC4，subdir 相对 assets", subdir=STR,
          max_dim={"type": "integer", "minimum": 1, "maximum": 16384},
          threads={"type": "integer", "minimum": 0, "maximum": 1024},
          skip_existing={"type": "boolean"})
_register(7, "bc7_inspect", "检查指定 DDS 或汇总项目全部 DDS", **FILE)
_register(4, "p3_environment", "set_p3_config，config 传草地、冲击波、SSR、Froxel、Forward+、贴花、粒子或 FL10 字段",
          "config", config=OBJ, **LIVE)
_register(4, "depth_decal", "upsert 传 decal 字段，remove 传 id，clear 清空",
          "action", action={**STR, "enum": ["upsert", "remove", "clear"]}, decal=OBJ, id=STR, **LIVE)
_register(4, "camera_sync", "get 读取相机，set 传 camera 字段，release 解除同步",
          "action", action={**STR, "enum": ["get", "set", "release"]}, camera=OBJ, **LIVE)
_register(5, "sequencer_inspect", "校验并读取 assets/cinematics/*.cinematic.json", "path", **FILE)
_register(5, "sequencer_edit", "排序并保存过场，document.keyframes 为含 time 秒的关键帧数组",
          "path document", **FILE, document=OBJ)
_register(5, "sequencer_live", "load 传 path 或 document，play 可先加载，seek 传 time 秒",
          "action", action={**STR, "enum": ["load", "play", "pause", "seek", "stop", "status"]},
          time={"type": "number", "minimum": 0, "maximum": 86400}, **FILE, document=OBJ, **LIVE)
_register(1, "live_profiler", "采样 DX11 GPU 各 Pass 均值(ms)、VA、几何、群体与视角",
          samples={"type": "integer", "minimum": 1, "maximum": 5}, **LIVE)
_register(1, "live_capture", "内联 DX11 PNG，或以 path 保存到 captures/ 或 assets/captures/",
          width={"type": "integer", "minimum": 1, "maximum": 4096},
          height={"type": "integer", "minimum": 1, "maximum": 4096}, **FILE, **LIVE)


BOOL = {"type": "boolean"}
UNIT = {"type": "number", "minimum": 0, "maximum": 1}
COORD = {**UNIT, "minimum": -1e9, "maximum": 1e9}
WET = {**UNIT, "maximum": .65}
PRESET = {"anyOf": [{**STR, "enum": ["none", "open_field", "cathedral", "cavern", "forest"]},
                    {"type": "integer", "minimum": 0, "maximum": 4}]}
P4_FIELDS = dict(local_shadow_enabled=BOOL, local_shadow_strength=UNIT, rain_puddle_strength=UNIT,
                 snow_cover_strength=UNIT, footprint_decals=BOOL, sscs_strength=UNIT,
                 reverb_preset=PRESET, reverb_wet=WET, gpu_combat_hud=BOOL, spring_bones=BOOL, slope_ik=BOOL)
P3_FIELDS = dict(grass=BOOL, grass_density=UNIT, grass_wind={**UNIT, "maximum": 3},
                 grass_height={**UNIT, "minimum": .35, "maximum": 2.2},
                 ssr=BOOL, ssr_strength={**UNIT, "maximum": 2})
CLIMATES = {
    # shadow, puddles, snow, SSCS, reverb, wet, grass density, SSR
    "rainy_sanctuary": (.8, .9, 0, .6, "cathedral", .38, .55, 1.2),
    "blizzard_citadel": (.6, 0, .95, .45, "cavern", .3, 0, .35),
    "cathedral_boss": (1, 0, 0, .9, "cathedral", .55, 0, .7),
    "forest_dawn": (.65, .15, 0, .4, "forest", .2, .95, .45),
}
P4_LIVE = dict(**LIVE, dry_run={**BOOL, "default": True})
P4_CONFIG = dict(type="object", properties=P4_FIELDS, required=[], additionalProperties=False)
_register(4, "ai_director_stage", "预演气候、灯光和运镜。lights 每项包含 id 和灯光属性，"
          "camera_track 为含 keyframes 的过场文档。dry_run=false 热推并按需截图、剖析",
          "climate_preset", climate_preset={**STR, "enum": [*CLIMATES, "custom"]},
          lights=dict(type="array", items=OBJ, minItems=0, maxItems=128), camera_track=OBJ,
          capture_live=BOOL, profile_live=BOOL, **P4_FIELDS, **P3_FIELDS, **P4_LIVE)
_register(4, "p4_set_environment", "设置 P4 环境、GPU 血条、弹簧骨骼、斜坡 IK 和混响",
          "config", config=P4_CONFIG, **P4_LIVE)
_register(4, "p4_sample_surface", "查询世界坐标的材质、湿润度和高度", "x y", x=COORD, y=COORD,
          **LIVE, dry_run=BOOL)
_register(4, "p4_set_reverb", "设置空间混响", "preset wet", preset=PRESET, wet=WET, **P4_LIVE)
_register(1, "map_health_audit", "发布体检、资源瘦身估算与联机 Desync 风险定位")
_register(7, "p4_asset_catalog", "列出模型、纹理、特效和场景资产，统计 BC7 覆盖率")

P5_FIELDS = dict(cloud_shadows=BOOL, cloud_shadow_strength=UNIT, cloud_shadow_scale=COORD,
                 cloud_shadow_speed=COORD, ssgi=BOOL, ssgi_strength=UNIT, water_caustics=BOOL,
                 water_caustics_strength=UNIT, water_ripples=BOOL, water_ripple_strength=UNIT,
                 distortion=BOOL, distortion_strength=UNIT, floating_texts=BOOL, crowd_fast_path=BOOL)
P5_ACTIONS = ["spawn_floating_texts", "clear_floating_texts", "spawn_distortion_wave",
              "clear_distortions", "set_unit_visual_fx", "clear_unit_visual_fx"]
PATCH_FIELDS = dict(x=COORD, y=COORD, radius={**COORD, "minimum": 0}, density=UNIT,
                    height={**COORD, "minimum": 0}, kind=dict(type="integer", minimum=0, maximum=4),
                    color=dict(type="array", items=UNIT, minItems=3, maxItems=4),
                    ground_blend=UNIT, jitter=UNIT)
PATCH = dict(type="object", properties=PATCH_FIELDS, required=["x", "y", "radius"],
             additionalProperties=False)
_register(3, "grass_brush", "草斑绘制、按圆内中心擦除、清空、列出或推送。默认离线预演",
          "action", action={**STR, "enum": ["paint", "erase", "clear", "list", "push"]},
          patches=dict(type="array", items=PATCH, minItems=0, maxItems=4096),
          push={**BOOL, "default": False}, **P4_LIVE)
_register(4, "p5_environment", "预演或设置 P5 环境", "config",
          config=dict(type="object", properties=P5_FIELDS, required=[], additionalProperties=False),
          **P4_LIVE)
_register(4, "p5_combat_fx", "预演或执行 P5 战斗特效", "action",
          action={**STR, "enum": P5_ACTIONS}, payload=OBJ, **P4_LIVE)
_register(7, "bg_live_capture", "后台检查或抓帧，实跑需要 WAR3PY_WAR3_EXE 绝对路径",
          action={**STR, "enum": ["health", "capture"]}, map_path=STR, **FILE,
          timeout_sec=LIVE["timeout_sec"], dry_run=P4_LIVE["dry_run"])

P6_LIVE = dict(**LIVE, port={"type": "integer", "minimum": 1, "maximum": 65535})
P6_OPS = ["set_p6_config", "camera_impulse", "visual_time_dilation", "post_pulse",
          "upsert_refract_shells", "clear_refract_shells", "spawn_gpu_movers", "clear_gpu_movers"]
_register(1, "hot_reload_modules", "重载本机已加载的 Python 模块，默认触发钩子", "modules",
          modules=dict(type="array", items=STR, minItems=1, maxItems=512), call_hook=BOOL, **P6_LIVE)
_register(1, "release_wizard", "项目体检、SDK 校验与打包，pack_map=false 仅检查", "project_dir",
          mode={**STR, "enum": ["release", "dev"]}, bc_replace_source=BOOL,
          verify_sdk=BOOL, run_audit=BOOL, pack_map=BOOL, output_path=STR)
_register(4, "scene_p6_primitives", "执行 P6 场景原语", "action",
          action={**STR, "enum": P6_OPS}, params=OBJ, **P6_LIVE)
_register(4, "audio_layer_control", "控制四轨混音，play 需要 path", "action layer_id",
          action={**STR, "enum": ["play", "fade", "stop"]},
          layer_id=dict(type="integer", minimum=0, maximum=3), path=STR, loop=BOOL,
          gain=UNIT, fade_sec=dict(type="number", minimum=0, maximum=3600), **P6_LIVE)


def get_mcp_server_catalog():
    return {d: [t["name"] for t in TOOLS.values() if t["domain"] == d] for d in DOMAINS}


def build_mcp_client_config(client_kind):
    frozen = getattr(sys, "frozen", False)
    entry = {"command": sys.executable, "args": ["--mcp"] if frozen else ["-m", "war3py_studio.mcp_server"]}
    if not frozen:
        entry["cwd"] = str(Path(__file__).resolve().parents[1])
    kind = client_kind.lower().replace(" ", "_")
    if kind == "codex":
        return f"[mcp_servers.{NAME}]\n" + "\n".join(
            f"{k} = {json.dumps(v, ensure_ascii=False)}" for k, v in entry.items())
    if kind not in ("antigravity", "cursor", "claude", "claude_code"):
        raise ValueError(client_kind)
    if not frozen:
        entry["env"] = {"PYTHONPATH": entry.pop("cwd")}
    if kind.startswith("claude"):
        entry["type"] = "stdio"
    return json.dumps({"mcpServers": {NAME: entry}}, ensure_ascii=False, indent=2)


def _check(value, schema):
    if "anyOf" in schema:
        for option in schema["anyOf"]:
            try:
                return _check(value, option)
            except ValueError:
                continue
        raise ValueError(f"参数应符合 {schema}")
    typ = schema["type"]
    types = {"object": (dict,), "array": (list,), "integer": (int,), "number": (float, int),
             "string": (str,), "boolean": (bool,)}
    if type(value) not in types[typ] or ("enum" in schema and value not in schema["enum"]):
        raise ValueError(f"参数应符合 {schema}")
    if typ in ("integer", "number"):
        if not math.isfinite(value) or not schema["minimum"] <= value <= schema["maximum"]:
            raise ValueError("数字超出允许范围")
    if typ == "string" and (not value.strip() or "\0" in value):
        raise ValueError("空字符串或 NUL")
    if typ == "array":
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise ValueError("操作数量无效")
        for item in value:
            _check(item, schema["items"])
    if "properties" in schema:
        props = schema["properties"]
        if value.keys() - props.keys() or set(schema["required"]) - value.keys():
            raise ValueError("参数缺失或存在未知字段")
        for key, item in value.items():
            _check(item, props[key])


def _local(raw, root=None):
    raw = str(raw)
    win = PureWindowsPath(raw)
    if (not raw.strip() or "\0" in raw or raw.startswith(("\\", "//"))
            or (root and (win.anchor or Path(raw).is_absolute()))
            or (win.drive and not win.root)
            or any(p == ".." or p.endswith((" ", ".")) or ":" in p or os.path.isreserved(p)
                   for p in win.parts if p != win.anchor)):
        raise ValueError("拒绝不安全的路径")
    path = (root / raw if root else Path(raw)).resolve()
    if str(path).startswith(("\\\\", "//")) or (root and not path.is_relative_to(root)):
        raise ValueError("路径越界")
    return path


@contextlib.contextmanager
def atomic_target(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as f:
        tmp = Path(f.name)
    try:
        yield tmp
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _default(value):
    return dataclasses.asdict(value) if dataclasses.is_dataclass(value) else str(value)


def _json(data):
    return json.dumps(data, ensure_ascii=False, default=_default, allow_nan=False)


def _save(path, data):
    with atomic_target(path) as tmp:
        tmp.write_text(_json(data), encoding="utf-8")


def _objects(root, name, args):
    path = _local(f"objects/{args['kind']}.json", root)
    data = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    key = args.get("id")
    if name.endswith("query"):
        if isinstance(data, list):
            return [v for v in data if not key or v.get("id") == key][:args.get("limit", 100)]
        return {k: data[k] for k in list(data)[:args.get("limit", 100)]} if not key else data.get(key)
    fields = args["fields"]
    if fields.get("id", key) != key:
        raise ValueError("ID 冲突")
    if isinstance(data, list):
        row = next((v for v in data if v.get("id") == key), None)
        if row is None:
            row = {"id": key}
            data.append(row)
    else:
        row = data.setdefault(key, {})
    row.update(fields)
    _save(path, data)
    return row


def _live(args, scene=None):
    host = args.get("host", "127.0.0.1")
    if host == "localhost":
        host = "127.0.0.1"
    timeout = args.get("timeout_sec", 3)
    if scene is not None:
        from .core.bridge_client import StudioBridgeClient
        client = StudioBridgeClient(host, 15679)
        try:
            if not client.connect(timeout) or not client.send_re_scene_apply(scene):
                raise ConnectionError("场景推送失败")
            return {"sent": True}
        finally:
            client.close()
    msg = {"type": args.get("action", "ping")}
    if msg["type"] == "exec":
        msg["code"] = args["code"]
    with socket.create_connection((host, 15679), timeout) as sock:
        sock.sendall((_json(msg) + "\n").encode())
        with sock.makefile("rb") as stream:
            return json.loads(stream.readline(4 << 20))


def _document(root, name, args):
    path = _local(args["path"], root)
    kind, op = name.split("_")
    if kind == "ui":
        from .ui_designer.schema import load_layout_file, save_layout_file, audit_layout_geometry
        if path.suffix != ".json":
            raise ValueError("需要布局 JSON")
        if op == "edit":
            with atomic_target(path) as tmp:
                return save_layout_file(tmp, args["document"])
        doc = load_layout_file(path)
        return audit_layout_geometry(doc) if op == "audit" else doc
    folder, suffix = ("scenes", ".scene.json") if kind == "scene" else ("timelines", ".unit_timeline.json")
    if path.parent != _local("assets/" + folder, root) or not path.name.endswith(suffix):
        raise ValueError(f"需要 assets/{folder}/*{suffix}")
    data = args["document"] if op == "edit" else json.loads(path.read_text("utf-8-sig"))
    if kind == "scene":
        from .core.render_scene_doc import RenderSceneDocument
        doc = RenderSceneDocument(data)
        data = json.loads(doc.to_json_str())
    else:
        from .core.unit_timeline_doc import UnitTimelineDocument
        doc = UnitTimelineDocument.from_dict(data)
        data = doc.to_dict()
    errors = doc.validate()
    if errors:
        raise ValueError(errors)
    if op == "edit":
        _save(path, data)
    if op == "push":
        return _live(args, data)
    return data


def _image_info(path):
    with path.open("rb") as stream:
        head = stream.read(32)
        if head.startswith(b"\x89PNG\r\n\x1a\n") and head[12:16] == b"IHDR":
            width, height = struct.unpack_from(">II", head, 16)
        elif head.startswith(b"BM"):
            width, height = struct.unpack_from("<ii", head, 18)
            height = abs(height)
        elif head.startswith(b"DDS "):
            height, width = struct.unpack_from("<II", head, 12)
        elif head.startswith((b"BLP1", b"BLP2")):
            width, height = struct.unpack_from("<II", head, 12)
        elif path.suffix.lower() == ".tga":
            width, height = struct.unpack_from("<HH", head, 12)
        elif head.startswith(b"\xff\xd8"):
            stream.seek(2)
            while stream.tell() < 4 << 20:
                marker, length = struct.unpack(">HH", stream.read(4))
                if marker in (0xffc0, 0xffc1, 0xffc2):
                    height, width = struct.unpack(">xHH", stream.read(5))
                    break
                if length < 2 or marker == 0xffda:
                    raise ValueError("JPEG 缺少尺寸")
                stream.seek(length - 2, 1)
            else:
                raise ValueError("JPEG 文件头过长")
        else:
            raise ValueError("需要 GLB、PNG、BMP、DDS、BLP、TGA 或 JPEG")
    if width <= 0 or height <= 0:
        raise ValueError("图片尺寸无效")
    return {"width": width, "height": height}


def _assets(root, name, args):
    assets = _local("assets", root)
    if name == "assets_list":
        result = []
        for item in assets.rglob("*"):
            path = _local(item.relative_to(root), root)
            if path.is_file():
                result.append(path.relative_to(root).as_posix())
                if len(result) >= args.get("limit", 100):
                    break
        return sorted(result)
    path = _local(args["path"], root)
    ext = path.suffix.lower()
    if name == "assets_import":
        if ext not in (".glb", ".fbx"):
            raise ValueError("仅支持 GLB/FBX")
        dest = _local("assets/models/" + path.name, root)
        with atomic_target(dest) as tmp:
            shutil.copyfile(path, tmp)
        return {"path": dest.relative_to(root).as_posix()}
    if ext == ".glb":
        from .core.gltf_importer import inspect_glb_file
        return inspect_glb_file(path)
    return _image_info(path)


@contextlib.contextmanager
def _stage(root, folders, *, publish=True):
    """Isolate multi-file writers, publishing changed files only on success."""
    import filecmp
    with tempfile.TemporaryDirectory(dir=root) as folder:
        stage = Path(folder)
        for sub in folders:
            src = _local(sub, root)
            if not src.exists():
                continue
            if src == root or src == stage:
                raise ValueError("项目子目录无效")
            for directory, dirs, files in os.walk(src):
                for child in dirs + files:
                    item = Path(directory) / child
                    if item.is_symlink() or item.is_junction():
                        raise ValueError("不支持链接目录或文件")
                target = stage / Path(directory).relative_to(root)
                target.mkdir(parents=True, exist_ok=True)
                for file in files:
                    shutil.copy2(Path(directory) / file, target / file)
        yield stage
        if not publish:
            return
        for item in stage.rglob("*"):
            rel = item.relative_to(stage)
            src = _local(rel, stage)
            dst = _local(rel, root)
            if src.is_file() and not (dst.is_file() and filecmp.cmp(src, dst, shallow=False)):
                with atomic_target(dst) as tmp:
                    shutil.copyfile(src, tmp)


def _vfx(name, args, root):
    try:
        from mmrfx_mcp.server import dispatch as delegate
    except ImportError as exc:
        raise RuntimeError(f"特效工具不可用，请安装 mmrfx_mcp.server ({exc})") from exc
    params = dict(args)
    params.pop("project_dir", None)
    for key in ("id", "base_id", "preset", "name"):
        if key in params and (PureWindowsPath(params[key]).name != params[key] or ".." in params[key] or ":" in params[key]):
            raise ValueError("需要特效标识符")
    if "sheet_id_or_png" in params:
        path = _local(params["sheet_id_or_png"], root)
        if path.suffix.lower() != ".png" or not path.is_file():
            raise ValueError("需要 PNG 文件")
        params["sheet_id_or_png"] = str(path)
    if params.get("host") == "localhost":
        params["host"] = "127.0.0.1"
    install = name == "vfx_install_project"
    with _stage(root, ["assets", "dist"]) if install else contextlib.nullcontext(root) as project:
        if install or name == "vfx_live_push":
            params["project_dir"] = str(project)
        reply = delegate({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "mmrfx_" + name[4:], "arguments": params}})
        if "error" in reply or reply["result"].get("isError"):
            raise RuntimeError(reply.get("error") or reply["result"]["content"])
        return reply["result"]


def _safe_child(root, raw):
    path = _local(raw, root)
    current = root
    for part in Path(raw).parts:
        current /= part
        if current.is_symlink() or current.is_junction():
            raise ValueError("拒绝符号链接或目录联接")
    return path


def _tree(folder):
    def fail(exc):
        raise exc

    for directory, dirs, files in os.walk(folder, onerror=fail):
        for name in dirs + files:
            path = Path(directory) / name
            if path.is_symlink() or path.is_junction():
                raise ValueError(f"拒绝链接: {name}")
        for name in files:
            yield Path(directory) / name


def _textures(root, name, args):
    from .core.bc_texture_baker import bake_project_textures, inspect_dds_header

    if name == "bc7_bake":
        assets = _safe_child(root, "assets")
        folder = _safe_child(assets, args["subdir"]) if "subdir" in args else assets
        if not folder.is_dir():
            raise ValueError("纹理目录不存在")
        for path in _tree(folder):
            if path.suffix.lower() == ".dds" and path.stat().st_nlink > 1:
                raise ValueError("拒绝覆盖硬链接 DDS")
        report = bake_project_textures(folder, max_dim=args.get("max_dim", 1024),
                                       skip_existing=args.get("skip_existing", True),
                                       threads=args.get("threads", 0))
        if report.get("exit_code"):
            raise RuntimeError(report.get("log_summary") or "纹理烘焙失败")
    else:
        single = "path" in args
        paths = [_safe_child(root, args["path"])] if single else _tree(root)
        files, invalid = [], []
        for path in paths:
            if path.suffix.lower() != ".dds":
                if single:
                    raise ValueError("需要 .dds 文件")
                continue
            rel = path.relative_to(root).as_posix()
            try:
                files.append(dict(path=rel, **inspect_dds_header(path)))
            except (ValueError, OSError) as exc:
                if single:
                    raise
                invalid.append(f"{rel}: {exc}")
        total = sum(f["file_bytes"] for f in files)
        rgba = sum(f["uncompressed_rgba_bytes"] for f in files)
        report = dict(files=files, count=len(files), invalid_dds=invalid, dds_bytes=total,
                      uncompressed_rgba_bytes=rgba, compression_ratio=rgba / total if total else 0)
    report["estimated_vram_saved_bytes"] = report["uncompressed_rgba_bytes"] - report["dds_bytes"]
    return report


def _number(value, label, low, high):
    if type(value) not in (int, float) or not low <= value <= high:
        raise ValueError(f"{label} 必须是 {low}..{high} 的有限数")
    return value


def _sequence(root, args):
    path = None
    if "path" in args:
        path = _safe_child(root, args["path"])
        if path.parent != root / "assets/cinematics" or not path.name.endswith(".cinematic.json"):
            raise ValueError("需要 assets/cinematics/*.cinematic.json")
    if "document" in args:
        doc = args["document"]
    else:
        doc = json.loads(path.read_text(encoding="utf-8-sig"))
    _json(doc)
    if not isinstance(doc, dict):
        raise ValueError("过场文档应为对象")
    frames = doc.get("keyframes")
    if not isinstance(frames, list) or not frames:
        raise ValueError("需要非空 keyframes")
    duration = _number(doc.get("duration", 86400), "duration", 0, 86400)
    limits = {"fov": (1, 179), "roll": (-180, 180), "exposure": (0, 64)}
    for frame in frames:
        if not isinstance(frame, dict):
            raise ValueError("关键帧应为对象")
        _number(frame.get("time"), "time", 0, duration)
        for key, value in frame.items():
            if key.lower() in limits:
                _number(value, key, *limits[key.lower()])
            if key in ("eye", "focus", "target", "position"):
                if not isinstance(value, list) or len(value) != 3:
                    raise ValueError(f"{key} 需要三维坐标")
                for component in value:
                    _number(component, key, -1e9, 1e9)
    ordered = sorted(frames, key=lambda f: f["time"])
    if any(a["time"] == b["time"] for a, b in zip(ordered, ordered[1:])):
        raise ValueError("关键帧时间重复")
    if "document" not in args and frames != ordered:
        raise ValueError("文件中关键帧时间必须递增")
    return path, dict(doc, keyframes=ordered)


def _exchange(args, packet, expected):
    host = args.get("host", "127.0.0.1")
    if host not in HOSTS:
        raise ValueError("仅允许本机连接")
    timeout = args.get("timeout_sec", 3)
    address = "::1" if host == "::1" else "127.0.0.1"
    deadline = time.monotonic() + timeout
    port = args.get("port", 15679)
    with socket.create_connection((address, port), timeout) as sock:
        sock.sendall((_json(packet) + "\n").encode())
        buf = bytearray()
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"等待 {expected} 超时")
            sock.settimeout(remaining)
            chunk = sock.recv(65536)
            if not chunk:
                raise ConnectionError(f"{port} 未返回 {expected}")
            buf.extend(chunk)
            if len(buf) > 96 << 20:
                raise ValueError(f"{port} 回包过大")
            if b"\n" not in chunk:
                continue
            while b"\n" in buf:
                line, _, buf = buf.partition(b"\n")
                if not line.strip():
                    continue
                reply = json.loads(line)
                if not isinstance(reply, dict) or reply.get("type") != expected:
                    continue
                _json(reply)
                if expected == "hot_reload_ack":
                    return reply
                if reply.get("ok", expected == "re_dx11_preview_frame") is not True:
                    raise RuntimeError(reply.get("error") or f"{expected} 请求失败")
                return reply


def _command(args, op, fields=None):
    if fields is not None and (not fields or "op" in fields):
        raise ValueError("命令参数不能为空或包含 op")
    ack = _exchange(args, {"type": "re_exec_json", "cmd": dict(fields or {}, op=op)},
                    "re_exec_json_ack")
    if ack.get("op") != op or not isinstance(ack.get("result"), dict):
        raise ValueError(f"无效的 {op} 回执")
    return ack["result"]


def _profile(args):
    count = args.get("samples", 1)
    timings = {}
    hits = units = 0
    for i in range(count):
        if i:
            time.sleep(1 / 60)
        reply = _exchange(args, {"type": "re_stats_request"}, "re_stats")
        dx = reply["stats"]["dx11"]
        for key, value in dx["gpu_pass_us"].items():
            timings.setdefault(key, []).append(_number(value, key, 0, 1e12))
        hits += _number(dx.get("crowd_pose_hits", 0), "crowd_pose_hits", 0, 1e18)
        units += _number(dx.get("crowd_lod_units", 0), "crowd_lod_units", 0, 1e18)
    return dict(dx, samples=count, crowd_pose_hit_rate=hits / units if units else None,
                gpu_pass_ms={k: sum(v) / len(v) / 1000 for k, v in timings.items()})


def _capture_path(root, raw):
    path = _safe_child(root, raw)
    if path.suffix.lower() != ".png" or not any(
            path.is_relative_to(root / folder) for folder in ("captures", "assets/captures")):
        raise ValueError("仅允许 captures/ 或 assets/captures/ 下的 PNG")
    return path


def _capture(root, args):
    path = None
    if "path" in args:
        path = _capture_path(root, args["path"])
    packet = dict(type="re_dx11_preview_capture", width=args.get("width", 1280),
                  height=args.get("height", 720), async_encode=False)
    frame = _exchange(args, packet, "re_dx11_preview_frame")
    data = base64.b64decode(frame["png_b64"], validate=True)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("无效 PNG")
    result = {k: frame[k] for k in ("width", "height", "ts_ms")}
    if path:
        with atomic_target(path) as tmp:
            tmp.write_bytes(data)
        result["path"] = path.relative_to(root).as_posix()
    else:
        result["png_b64"] = frame["png_b64"]
    return result


def _p3_live(root, name, args):
    action = args.get("action")
    if name == "live_profiler":
        return _profile(args)
    if name == "live_capture":
        return _capture(root, args)
    if name == "p3_environment":
        return _command(args, "set_p3_config", args["config"])
    if name == "camera_sync":
        if action == "get":
            return _command(args, "camera_sync_get")
        return _command(args, "camera_sync_set", args["camera"] if action == "set" else {"enabled": False})
    if name == "depth_decal":
        if action == "clear":
            return _command(args, "clear_depth_decals")
        if action == "remove":
            return _command(args, "remove_depth_decal", {"id": args["id"]})
        return _command(args, "upsert_depth_decal", args["decal"])
    sources = len(args.keys() & {"path", "document"})
    if sources > 1 or (action == "load" and not sources) or (sources and action not in ("load", "play")):
        raise ValueError("load 需要 path 或 document 二选一，play 可选其一")
    if sources:
        _, doc = _sequence(root, args)
        loaded = _command(args, "sequencer_load", {"document": doc})
        if action == "load":
            return loaded
    return _command(args, "sequencer_" + action, {"time": args["time"]} if action == "seek" else None)


def _pack_w3pack(cfg, mode, replace):
    """Build from the staged LNI tree without passing new flags to convert_map."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
    exe = base / "tools/w3pack/w3pack.exe"
    stage = Path(cfg.project_dir)
    source = _safe_child(stage, Path(cfg.map_lni_dir).relative_to(stage))
    output = _safe_child(stage, Path(cfg.map_w3x_path).relative_to(stage))
    if not source.is_dir():
        raise ValueError("缺少 LNI 地图目录")
    output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(exe), "--mode", mode, "--input", str(source), "--output", str(output)]
    if mode == "release" and replace:
        cmd.append("--bc-replace-source")
    output.unlink(missing_ok=True)  # Only the isolated copy can be removed.
    result = subprocess.run(cmd, cwd=stage, timeout=300, capture_output=True,
                            text=True, encoding="utf-8", errors="replace")
    if result.returncode or not output.is_file() or not output.stat().st_size:
        raise RuntimeError((result.stderr or result.stdout)[-4096:] or "w3pack 未生成地图")
    return _safe_child(stage, output.relative_to(stage))


def _director_commands(args):
    climate = args["climate_preset"]
    p3, p4 = {}, {}
    if climate != "custom":
        shadow, rain, snow, sscs, preset, wet, density, ssr = CLIMATES[climate]
        p4.update(local_shadow_enabled=True, local_shadow_strength=shadow, rain_puddle_strength=rain,
                  snow_cover_strength=snow, footprint_decals=True, sscs_strength=sscs,
                  reverb_preset=preset, reverb_wet=wet)
        p3.update(grass=bool(density), grass_density=density, ssr=True, ssr_strength=ssr)
    p3.update({k: args[k] for k in P3_FIELDS if k in args})
    p4.update({k: args[k] for k in P4_FIELDS if k in args})
    commands = []
    if p3:
        commands.append(dict(op="set_p3_config", **p3))
    if p4:
        commands.append(dict(op="set_p4_config", **p4))
    seen = set()
    for item in args.get("lights", []):
        light = item.copy()
        uid = light.pop("id", None)
        _check(uid, STR)
        if len(uid) > 256 or uid in seen or not light:
            raise ValueError("灯光需要唯一 id 和属性")
        seen.add(uid)
        for key, value in light.items():
            if key in ("position", "pos", "direction", "color"):
                _check(value, dict(type="array", minItems=3, maxItems=3,
                                   items=COORD if key != "color" else UNIT))
            elif key in ("intensity", "radius", "range"):
                _number(value, key, 0, 1e9)
            elif key in ("enabled", "cast_shadow"):
                _check(value, BOOL)
            elif key == "type":
                _check(value, {**STR, "enum": ["point", "spot", "directional"]})
            else:
                raise ValueError(f"未知灯光属性 {key}")
        commands.append(dict(op="re_light_update", object_id=uid, light=light, scene_key="studio_live"))
    if "camera_track" in args:
        _, doc = _sequence(None, {"document": args["camera_track"]})
        commands.extend([dict(op="sequencer_load", document=doc), dict(op="sequencer_play")])
    return commands


def _p4_live(name, args):
    _json(args)
    if name == "ai_director_stage":
        commands = _director_commands(args)
    elif name in ("p4_set_environment", "p5_environment"):
        if not args["config"]:
            raise ValueError("config 不能为空")
        commands = [dict(op="set_p5_config" if name == "p5_environment" else "set_p4_config",
                         **args["config"])]
    elif name == "p5_combat_fx":
        payload = args.get("payload", {})
        if "op" in payload or (not payload and not args["action"].startswith("clear_")):
            raise ValueError("payload 缺失或包含 op")
        commands = [dict(payload, op=args["action"])]
    elif name == "p4_sample_surface":
        commands = [dict(op="sample_surface_material", x=args["x"], y=args["y"])]
    else:
        commands = [dict(op="audio_reverb_set", preset=args["preset"], wet=args["wet"])]
    for command in commands if name != "p5_combat_fx" else ():
        for key in ("preset", "reverb_preset"):
            if isinstance(command.get(key), str):
                command[key] = PRESET["anyOf"][0]["enum"].index(command[key])
    dry = args.get("dry_run", name != "p4_sample_surface")
    result = dict(dry_run=dry, commands=commands, results=[], status="dry_run" if dry else "ok",
                  capture_live=args.get("capture_live", False), profile_live=args.get("profile_live", False))
    if dry:
        return result
    try:
        for command in commands:
            fields = command.copy()
            op = fields.pop("op")
            if op == "re_light_update":
                from .core.bridge_client import StudioBridgeClient
                host = "::1" if args.get("host") == "::1" else "127.0.0.1"
                client = StudioBridgeClient(host, 15679)
                try:
                    fields["light_dict"] = fields.pop("light")
                    if not client.connect(args.get("timeout_sec", 3)) or not client.send_re_light_update(**fields):
                        raise ConnectionError("灯光推送失败")
                    reply = {"sent": True}
                finally:
                    client.close()
            else:
                reply = _command(args, op, fields or None)
                if reply.get("ok") is False:
                    raise RuntimeError(reply.get("error") or op)
            result["results"].append(dict(op=op, result=reply))
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, OverflowError) as exc:
        return dict(result, status="degraded", failed_step=op, error=str(exc))
    for step in ("capture", "profile"):
        if not result[step + "_live"]:
            continue
        try:
            if step == "capture":
                result[step] = _capture(None, args)
            else:
                profile = _profile(args)
                timings = profile["gpu_pass_ms"]
                p5 = {"float_text", "distortion"}
                result[step] = dict(profile, pass_count=len(timings),
                                    expected_pass_count=17 + len(p5 & timings.keys()),
                                    missing_p5=sorted(p5 - timings.keys()),
                                    slowest_pass=max(timings, key=timings.get, default=None),
                                    missing_p4=sorted({"local_shadow", "combat_hud"} - timings.keys()))
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            result.update(status="degraded")
            result[step] = {"error": str(exc)}
    return result


def _grass_brush(root, args):
    path = _safe_child(root, "assets/d4_pbr/d4_grass_patches.json")
    doc = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {"patches": []}
    if not isinstance(doc, dict) or not isinstance(doc.get("patches"), list):
        raise ValueError("无效草斑文件")
    doc.setdefault("version", 1)
    _json(doc)
    patches = doc["patches"]
    for patch in patches:
        if not isinstance(patch, dict):
            raise ValueError("无效草斑")
        _check({k: v for k, v in patch.items() if k in PATCH_FIELDS}, PATCH)
    action = args["action"]
    brushes = args.get("patches", [])
    if action in ("paint", "erase") and (not brushes or any(b["radius"] <= 0 for b in brushes)):
        raise ValueError("需要正半径草刷")
    if action == "paint":
        patches.extend(dict({"density": 1, "height": 1, "color": [1, 1, 1], "kind": 0,
                             "ground_blend": 0, "jitter": 0}, **b) for b in brushes)
    elif action == "erase":
        patches[:] = [p for p in patches if not any(
            math.hypot(p["x"] - b["x"], p["y"] - b["y"]) <= b["radius"] for b in brushes)]
    elif action == "clear":
        patches.clear()
    dry = args.get("dry_run", True)
    push = action == "push" or args.get("push", False)
    result = dict(dry_run=dry, action=action, push=push, count=len(patches), patches=patches,
                  version=doc["version"], path=path.relative_to(root).as_posix(), saved=False)
    if not dry and action in ("paint", "erase", "clear"):
        _save(path, doc)
        result["saved"] = True
    if push and not dry:
        try:
            ack = (_command(args, "set_grass_patches", {"patches": patches}) if patches
                   else _command(args, "clear_grass_patches"))
            if ack.get("ok") is False:
                raise RuntimeError(ack.get("error") or "草斑推送失败")
            result["live"] = ack
        except (OSError, ValueError, RuntimeError) as exc:
            result.update(status="degraded", error=str(exc))
    return result


def _bg_capture(root, args):
    from .core.bg_war3_runner import BackgroundWar3Runner
    path = _capture_path(root, args.get("path", "captures/war3.png"))
    map_path = _safe_child(root, args["map_path"]) if "map_path" in args else None
    if map_path and map_path.suffix.lower() not in (".w3x", ".w3m"):
        raise ValueError("需要 w3x 或 w3m 地图")
    exe = os.getenv("WAR3PY_WAR3_EXE")
    plan = dict(action=args.get("action", "capture"), dry_run=args.get("dry_run", True),
                path=path.relative_to(root).as_posix(), map_path=args.get("map_path"),
                war3_exe=exe, no_activate=True, wShowWindow=4, z_order="HWND_BOTTOM",
                ex_style="WS_EX_NOACTIVATE", print_window_flags=3, terminate_child_only=True)
    if plan["dry_run"]:
        return plan
    if not exe or not Path(exe).is_absolute() or (map_path and not map_path.is_file()):
        raise ValueError("请设置 WAR3PY_WAR3_EXE 绝对路径并检查地图")
    with BackgroundWar3Runner(_local(exe), map_path, args.get("timeout_sec", 20)) as runner:
        if not runner.is_war3_in_background():
            raise RuntimeError("War3 未处于后台")
        if plan["action"] == "capture":
            data = runner.capture()
            with atomic_target(path) as tmp:
                tmp.write_bytes(data)
    return dict(plan, background=True)


def _run(name, args):
    if name == "hot_reload_modules":
        from .core.release_wizard import valid_module
        if not all(map(valid_module, args["modules"])):
            raise ValueError("请提供点分模块名")
        return _exchange(args, dict(type=name, modules=args["modules"],
                                    call_hook=args.get("call_hook", True)), "hot_reload_ack")
    if name == "scene_p6_primitives":
        return _command(args, args["action"], args.get("params") or None)
    if name == "audio_layer_control":
        if args["action"] == "play" and "path" not in args:
            raise ValueError("play 需要 path")
        fields = {k: args[k] for k in ("layer_id", "path", "loop", "gain", "fade_sec") if k in args}
        return _command(args, "audio_layer_" + args["action"], fields)
    if name in ("ai_director_stage", "p4_set_environment", "p4_sample_surface", "p4_set_reverb",
                "p5_environment", "p5_combat_fx"):
        return _p4_live(name, args)
    if name == "live_exec":
        return _live(args)
    live = name in ("live_profiler", "live_capture", "p3_environment", "depth_decal",
                    "camera_sync", "sequencer_live")
    if live and "path" not in args and "project_dir" not in args:
        return _p3_live(None, name, args)
    from .config import StudioConfig, load_config
    cfg = StudioConfig() if "project_dir" in args else load_config()
    root = _local(args.get("project_dir", cfg.project_dir))
    if not root.is_dir():
        raise ValueError("项目目录不存在")
    cfg.project_dir = str(root)
    if name == "release_wizard":
        from .core.release_wizard import run_release_pipeline
        options = dict(args, project_dir=root)
        if "output_path" in args:
            raw = Path(args["output_path"])
            options["output_path"] = _safe_child(root, raw.relative_to(root) if raw.is_absolute() else raw)
        return run_release_pipeline(**options)
    if name == "grass_brush":
        return _grass_brush(root, args)
    if name == "bg_live_capture":
        return _bg_capture(root, args)
    if name in ("map_health_audit", "p4_asset_catalog"):
        from .core.map_health_auditor import audit_project_health, asset_catalog
        return audit_project_health(root) if name == "map_health_audit" else asset_catalog(root)
    cfg.map_name = args.get("map_name", cfg.map_name)
    if live:
        return _p3_live(root, name, args)
    if name.startswith("bc7_"):
        return _textures(root, name, args)
    if name in ("sequencer_edit", "sequencer_inspect"):
        path, document = _sequence(root, args)
        if name == "sequencer_edit":
            _save(path, document)
        return {"path": args["path"], "document": document}
    if name.startswith("objects_"):
        return _objects(root, name, args)
    if name.startswith(("ui_", "scene_", "timeline_")):
        return _document(root, name, args)
    if name.startswith("assets_"):
        return _assets(root, name, args)
    if name == "shader_cook":
        from .core.render_scene_doc import ShaderCookService
        source = _local(args["path"], root)
        if source.suffix.lower() != ".hlsl":
            raise ValueError("需要 HLSL")
        output = _local(source.relative_to(root).with_suffix(".mmrs"), root)
        with atomic_target(output) as tmp:
            result = ShaderCookService().cook_hlsl(source, tmp)
            if not result.ok or not tmp.stat().st_size:
                raise ValueError(result.stderr or result.stdout or "编译失败")
        return {"output": str(output)}
    if PureWindowsPath(cfg.map_name).name != cfg.map_name:
        raise ValueError("地图名无效")
    _local(cfg.map_name, root)
    maps = "dist/maps"
    if name == "workspace_info":
        return {"project_dir": str(root), "map_name": cfg.map_name,
                "map": str(_local(Path(cfg.map_w3x_path).relative_to(root), root)),
                "sdk": str(cfg.runtime_sdk_dir)}
    if name.startswith("terrain_"):
        from .terrain_editor.ai_bridge import execute_offline_terrain_action
        action = {"terrain_inspect": "scene", "terrain_edit": "ops",
                  "terrain_audit": "audit", "terrain_render_topdown": "snapshot"}[name]
        payload = {}
        if action == "ops":
            payload = {"ops": args["ops"], "auto_save": True}
        with _stage(root, [maps], publish=action == "ops") as stage:
            cfg.project_dir = str(stage)
            if action == "snapshot":
                png = stage / "preview.png"
                payload = {"mode": "topdown", "out_path": str(png)}
            result = execute_offline_terrain_action(cfg, action, payload)
            if result.get("ok") is False:
                raise ValueError(result)
            if action == "snapshot":
                image = next(stage.glob("preview*.png"))
                data = _local(image.name, stage).read_bytes()
                if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise ValueError("未生成有效 PNG")
                return {"content": [{"type": "image", "mimeType": "image/png",
                                     "data": base64.b64encode(data).decode()}]}
            return result
    if name == "pack_map" and args["mode"] in ("dev", "release"):
        inputs = [maps, "assets", "src"]
        for folder in inputs:
            _safe_child(root, folder)
        with _stage(root, inputs, publish=False) as stage:
            cfg.project_dir = str(stage)
            output = _pack_w3pack(cfg, args["mode"], args.get("bc_replace_source", False))
            with atomic_target(_safe_child(root, output.relative_to(stage))) as tmp:
                shutil.copyfile(output, tmp)
        return 0
    from . import runner
    folders = {"pack_map": [maps], "sync_sdk": ["src", "dist"], "tables_parse": ["tables", "src"]}
    with _stage(root, folders[name]) as stage:
        cfg.project_dir = str(stage)
        if name == "pack_map":
            result = runner.convert_map(cfg, args["mode"])
        elif name == "sync_sdk":
            result = runner.sync_project_engine_sdk(cfg)
        else:
            result = runner.run_parse_tables(cfg)
        if result is False or (type(result) is int and result) or (isinstance(result, dict) and result.get("ok") is False):
            raise RuntimeError(result)
        return result


def _call(params):
    name = params.get("name")
    args = params.get("arguments", {})
    _check(args, TOOLS[name]["inputSchema"])
    key = name.removeprefix("studio_")
    if key.startswith(("bc7_", "sequencer_")) or key in (
            "live_profiler", "live_capture", "p3_environment", "depth_decal", "camera_sync"):
        _json(args)
    if key.startswith("vfx_"):
        root = _local(args.get("project_dir", Path.cwd()))
        if not root.is_dir():
            raise ValueError("需要有效 project_dir")
        return _vfx(key, args, root)
    result = _run(key, args)
    if key == "terrain_render_topdown":
        return result
    return {"content": [{"type": "text", "text": _json(result)}]}


def dispatch(req):
    with contextlib.redirect_stdout(sys.stderr):
        reply = {"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None}
        if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
            return dict(reply, error={"code": -32600, "message": "Invalid request"})
        if "id" not in req:
            return None
        method = req["method"]
        params = req.get("params", {})
        if not isinstance(params, dict):
            return dict(reply, error={"code": -32602, "message": "Invalid params"})
        if method == "initialize":
            version = params.get("protocolVersion")
            result = {"protocolVersion": version if version in VERSIONS else VERSIONS[-1],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": NAME, "version": "1.0.0"}}
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            # Preserve the original catalog as page one for legacy clients.
            cursor = params.get("cursor")
            tools = list(TOOLS.values())
            if cursor is None:
                result = {"tools": tools[:30], "nextCursor": "p3"}
            elif cursor == "p3":
                result = {"tools": tools[30:40], "nextCursor": "p4"}
            elif cursor == "p4":
                result = {"tools": tools[40:46], "nextCursor": "p5"}
            elif cursor == "p5":
                result = {"tools": tools[46:50], "nextCursor": "p6"}
            elif cursor == "p6":
                result = {"tools": tools[50:]}
            else:
                return dict(reply, error={"code": -32602, "message": "Invalid cursor"})
        elif method == "tools/call":
            try:
                result = _call(params)
            except Exception as exc:
                result = {"isError": True, "content": [{"type": "text", "text": str(exc) or type(exc).__name__}]}
        else:
            return dict(reply, error={"code": -32601, "message": "Method not found"})
        return dict(reply, result=result)


def main():
    inp, out = sys.stdin, sys.stdout
    if inp is None or out is None:
        import msvcrt
        import ctypes
        def pipe(handle, mode, flag):
            get = ctypes.windll.kernel32.GetStdHandle
            get.restype = ctypes.c_void_p
            return os.fdopen(msvcrt.open_osfhandle(get(handle), os.O_BINARY | flag), mode)
        inp = pipe(-10, "rb", os.O_RDONLY)
        out = pipe(-11, "wb", os.O_WRONLY)
    inp, out = getattr(inp, "buffer", inp), getattr(out, "buffer", out)
    limit = 16 << 20
    while line := inp.readline(limit + 1):
        if not line.strip():
            continue
        framed = line.lower().startswith(b"content-length:")
        try:
            if len(line) > limit:
                return 1
            if framed:
                size = int(line.split(b":", 1)[1])
                if not 0 < size <= limit:
                    return 1
                while header := inp.readline(8192):
                    if not header.strip():
                        break
                line = inp.read(size)
            reply = dispatch(json.loads(line))
            if reply is None:
                continue
            data = _json(reply).encode()
        except (ValueError, RecursionError, UnicodeError):
            data = b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}'
        if framed:
            out.write(f"Content-Length: {len(data)}\r\n\r\n".encode() + data)
        else:
            out.write(data + b"\n")
        out.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
