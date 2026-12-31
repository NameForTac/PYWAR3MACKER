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
import sys
import tempfile

NAME = "war3py-studio"
VERSIONS = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
DOMAINS = ("工作台与构建测试", "物编与配表", "地形与 3D 视口", "场景光照与 HLSL",
           "动作时间轴与特效工坊", "UI 设计器", "3D 模型与资产管理")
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
    name = "studio_" + name
    TOOLS[name] = dict(name=name, description=description, inputSchema=schema,
                       domain=DOMAINS[domain - 1], _meta={"domain": DOMAINS[domain - 1]})


_register(1, "workspace_info", "查看项目、地图和 SDK", **MAP)
_register(1, "pack_map", "解包 lni 或构建 obj/slk 地图", "mode", **MAP,
          mode={**STR, "enum": ["lni", "obj", "slk"]})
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
    typ = schema["type"]
    types = {"object": (dict,), "array": (list,), "integer": (int,), "number": (float, int), "string": (str,)}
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


def _run(name, args):
    if name == "live_exec":
        return _live(args)
    from .config import StudioConfig, load_config
    cfg = StudioConfig() if "project_dir" in args else load_config()
    root = _local(args.get("project_dir", cfg.project_dir))
    if not root.is_dir():
        raise ValueError("项目目录不存在")
    cfg.project_dir = str(root)
    cfg.map_name = args.get("map_name", cfg.map_name)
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
            result = {"tools": list(TOOLS.values())}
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
