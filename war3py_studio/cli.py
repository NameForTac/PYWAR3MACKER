"""命令行入口：支持所有自动化流程的脚本化调用。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import __version__
from .checker import run_env_check
from .config import load_config, save_config
from .path_sync import sync_all_paths
from .project_meta import ProjectMeta, load_project_meta
from .runner import (
    build_release,
    convert_map,
    init_new_project,
    kill_war3,
    pack_venv_dll,
    run_parse_tables,
    run_sync_assets,
    smart_run_map,
    sync_map_meta,
    sync_project_engine_sdk,
    verify_pakcrate,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="war3py",
        description="魔兽3 Python 作图一键化工具箱 CLI（不带参数直接启动桌面界面）",
    )
    parser.add_argument("-V", "--version", action="version", version=f"War3Py Studio {__version__}")
    parser.add_argument("--project", help="临时指定项目目录")
    parser.add_argument("--tools", help="临时指定 tools 目录")
    parser.add_argument("--map", dest="map_name", help="临时指定地图名（不含 .w3x）")

    sub = parser.add_subparsers(dest="command")
    sub.add_parser("mcp", help="启动七大工作台 MCP stdio 服务")

    sub.add_parser("check", help="执行环境、工具链与路径体检")

    p_sync = sub.add_parser("sync", help="同步 pyvenv.cfg、debug.py 与 war3map.py 路径")
    p_sync.add_argument("--dry-run", action="store_true", help="仅预览变更，不写入文件")

    sub.add_parser("lni", help="地图 .w3x -> Lni 解包")
    sub.add_parser("obj", help="Lni -> 地图 .w3x 编译")
    sub.add_parser("slk", help="Lni -> 优化版 _slk.w3x 编译")
    p_run = sub.add_parser("run", help="智能编译（若 Lni 更新）并启动魔兽测试")
    p_run.add_argument(
        "-p",
        "--players",
        type=int,
        default=1,
        help="测试人数：1=单人启动，2~12=使用 KKWE + 多人测试插件启动本机联机测试",
    )
    sub.add_parser("kill-war3", help="强制结束卡死的魔兽争霸3进程")

    sub.add_parser("verify-pack", help="校验零 LGPL MPAK 内存包与 Runtime SDK 清单完整性")
    sub.add_parser("sync-sdk", help="将当前 Studio 32 位 runtime_sdk（存根/mmr_render/自举文件）同步到目标地图项目")
    p_inst_sdk = sub.add_parser("install-sdk", help="从本地 ZIP 包或 sdk_packages.json 原子安装/升级 32 位引擎库")
    p_inst_sdk.add_argument("source", help="本地 runtime_sdk_vX.Y.Z.zip 或 sdk_packages.json 路径")
    sub.add_parser("pack", help="打包 .venv-3.14.3 为 dist/resources.mpak")
    sub.add_parser("parse-tables", help="解析 tables/ 下的 .xlsx 和 .csv 到 src/data/")
    sub.add_parser("sync-assets", help="同步 assets/ 美术资源到 Lni resource/ 与 imp.ini")
    p_meta = sub.add_parser("set-map-info", help="设置地图真实名称/作者/描述并同步到 w3i.ini")
    p_meta.add_argument("--real-name", required=True, help="地图真实名称（支持魔兽颜色码）")
    p_meta.add_argument("--author", default="", help="作者名")
    p_meta.add_argument("--players", default="", help="推荐玩家")
    p_meta.add_argument("--desc", default="", help="地图描述")
    sub.add_parser("release", help="执行一键发布流水线（表格 + 资源 + DLL + 无控制台 SLK）")

    p_init = sub.add_parser("init-project", help="创建干净的新图项目骨架")
    p_init.add_argument("target_dir", help="新项目目录路径")
    p_init.add_argument("--name", default="new_map", help="地图名称")
    p_init.add_argument("--template-w3x", default="", help="可选：指定本地任意 .w3x 作为底图")
    p_init.add_argument("--runtime", default="python314", choices=("python314", "lua551"), help="脚本运行时模式（python314 或 lua551）")

    p_gltf = sub.add_parser("import-gltf", help="导入并检查 glTF/GLB/FBX 3D 骨骼模型资产")
    p_gltf.add_argument("glb_path", help="源 .glb / .gltf / .fbx 模型路径")
    p_gltf.add_argument("--out", default="", help="可选：目标输出目录（默认当前项目 assets/models）")

    p_fbx = sub.add_parser("import-fbx", help="纯 Python 离线将 .fbx 骨骼模型转为 glTF 2.0 .glb 并支持 VAT 烘焙预检")
    p_fbx.add_argument("fbx_path", help="源 .fbx 模型路径（支持 Kaydara Binary v7.1-v7.7 与 ASCII）")
    p_fbx.add_argument("--out", default="", help="输出 .glb 路径（留空则导入当前项目 assets/models/）")
    p_fbx.add_argument("--scale", default="auto", help="缩放选项：auto（自动 cm->m）/ wc3 / 正浮点数（如 1.0）")
    p_fbx.add_argument("--bake-vat-check", action="store_true", help="使用 32 位 mmr_engine.dll 实测验证解析、骨骼混合与 VAT 烘焙")

    p_diff = sub.add_parser("desync-diff", help="对比双方联机异步快照 JSON 定位首帧分叉点")
    p_diff.add_argument("host_json", help="房主端同步快照 JSON 路径")
    p_diff.add_argument("client_json", help="客户端同步快照 JSON 路径")

    # ── 地形编辑器外部 AI 联动（标准 MCP stdio Server + 单次 CLI 调用） ──
    p_mcp = sub.add_parser("terrain-mcp", help="启动地形编辑器标准 MCP stdio Server（供外部 AI 直连）")
    p_mcp.add_argument("--port", type=int, default=15680, help="优先连接的桌面端 AI 联动端口（默认 15680）")
    p_mcp.add_argument("--project", dest="sub_project", help="可选：指定离线回退项目目录")
    p_mcp.add_argument("--map", dest="sub_map_name", help="可选：指定离线回退地图名")

    p_tai = sub.add_parser("terrain-ai", help="通过 CLI 调用地形 AI 桥接（实时连桌面端或自动离线改盘）")
    p_tai.add_argument(
        "action",
        choices=(
            "status", "scene", "catalog", "audit", "snapshot", "apply", "camera", "undo", "redo", "save",
            "design-schema", "design-compile", "design-prompt", "design-autofix", "design-inspect-pack",
            "design-rollback", "design-auto-roads", "design-extract", "design-patch", "design-export-py",
        ),
        help="要执行的地形 AI 动作",
    )
    p_tai.add_argument("--port", type=int, default=15680, help="桌面端 AI 联动端口（默认 15680）")
    p_tai.add_argument("--offline", action="store_true", help="跳过实时 GUI 检测，直接离线操作磁盘地图文件")
    p_tai.add_argument("--project", dest="sub_project", help="可选：指定项目目录")
    p_tai.add_argument("--map", dest="sub_map_name", help="可选：指定地图名")
    p_tai.add_argument("--grid", type=int, default=16, help="scene: 粗略俯视 ASCII 采样网格大小（默认 16）")
    p_tai.add_argument("--kind", default="doodad", help="catalog: doodad / destructable / unit / tile / all")
    p_tai.add_argument("--q", default="", help="catalog: 关键字过滤")
    p_tai.add_argument("--limit", type=int, default=50, help="catalog: 最大返回条数")
    p_tai.add_argument("--mode", default="both", choices=("both", "3d", "topdown"), help="snapshot: 截图模式")
    p_tai.add_argument("--pathing", default="off", help="snapshot: 通行叠加层（off/basic/wpm_fine/buildable 等）")
    p_tai.add_argument("--out", default="", help="snapshot: 输出 PNG 路径")
    p_tai.add_argument("--ops-file", default="", help="apply: 包含 ops 列表或 {ops:[...]} 的 JSON 文件路径")
    p_tai.add_argument("--ops-json", default="", help="apply: 直接传入 JSON 字符串")
    p_tai.add_argument("--label", default="CLI AI 地形操作", help="apply: 撤销记录标题")
    p_tai.add_argument("--no-save", action="store_true", help="apply: 仅实时预览不自动落盘")
    p_tai.add_argument("--prompt", default="", help="design-prompt: 自然语言地形描述")
    p_tai.add_argument("--snapshot-id", default="", help="design-rollback: 指定快照 ID（留空回滚最近一次）")
    p_tai.add_argument("--x", type=float, default=None, help="camera: 目标世界 X")
    p_tai.add_argument("--y", type=float, default=None, help="camera: 目标世界 Y")
    p_tai.add_argument("--distance", type=float, default=None, help="camera: 镜头距离")
    p_tai.add_argument("--yaw", type=float, default=None, help="camera: 偏航角")
    p_tai.add_argument("--pitch", type=float, default=None, help="camera: 俯视角")

    return parser


def run_cli(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "mcp":
        from .mcp_server import main
        return main()

    cfg = load_config()
    if args.project or getattr(args, "sub_project", None):
        cfg.project_dir = str(Path(getattr(args, "sub_project", None) or args.project).resolve())
    if args.tools:
        cfg.tools_dir = str(Path(args.tools).resolve())
    if args.map_name or getattr(args, "sub_map_name", None):
        cfg.map_name = str(getattr(args, "sub_map_name", None) or args.map_name)

    cmd = args.command
    if cmd == "check":
        items = run_env_check(cfg)
        errors = 0
        warns = 0
        for item in items:
            if item.level == "ERROR":
                errors += 1
            elif item.level == "WARN":
                warns += 1
            print(f"[{item.level:<5}] ({item.category}) {item.title}: {item.detail}")
            if item.hint:
                print(f"        建议: {item.hint}")
        print(f"\n体检完成: {len(items) - errors - warns} 通过, {warns} 警告, {errors} 错误")
        return 1 if errors else 0

    if cmd == "sync":
        for line in sync_all_paths(cfg, dry_run=args.dry_run):
            print(line)
        if not args.dry_run:
            save_config(cfg)
        return 0

    if cmd in ("lni", "obj", "slk"):
        return convert_map(cfg, cmd)
    if cmd == "run":
        return 0 if smart_run_map(cfg, player_count=max(1, int(args.players or 1))) else 1
    if cmd == "kill-war3":
        kill_war3()
        return 0
    if cmd == "verify-pack":
        return verify_pakcrate(cfg)
    if cmd == "sync-sdk":
        res = sync_project_engine_sdk(cfg)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if cmd == "install-sdk":
        from .app_updater import install_local_sdk_package

        manifest = install_local_sdk_package(Path(args.source), cfg.runtime_sdk_dir)
        print(json.dumps({
            "ok": True,
            "sdk_version": manifest.sdk_version,
            "abi_version": manifest.abi_version,
            "target": str(cfg.runtime_sdk_dir),
        }, ensure_ascii=False, indent=2))
        return 0
    if cmd == "pack":
        return pack_venv_dll(cfg)
    if cmd == "parse-tables":
        return run_parse_tables(cfg)
    if cmd == "sync-assets":
        return run_sync_assets(cfg)
    if cmd == "set-map-info":
        meta = load_project_meta(cfg.project_path, cfg.map_lni_dir, default_name=cfg.map_name)
        meta.real_name = args.real_name
        meta.loading_title = args.real_name
        if args.author:
            meta.author = args.author
        if args.players:
            meta.players = args.players
        if args.desc:
            meta.description = args.desc
        return 0 if sync_map_meta(cfg, meta) else 1
    if cmd == "release":
        return 0 if build_release(cfg) else 1
    if cmd == "init-project":
        custom_w3x = Path(args.template_w3x) if args.template_w3x else None
        return 0 if init_new_project(
            Path(args.target_dir),
            args.name,
            cfg.project_path,
            cfg=cfg,
            custom_w3x=custom_w3x,
            script_runtime=str(getattr(args, "runtime", "python314") or "python314"),
        ) else 1
    if cmd == "import-gltf":
        raw_src = str(args.glb_path)
        raw_out = str(args.out or "").strip()
        if raw_src.lower().endswith(".fbx"):
            from .core import fbx_importer

            # Pass unresolved raw paths so validate_safe_fs_path blocks '..' and NTFS junctions
            dst_root = raw_out if raw_out else cfg.project_path
            manifest = fbx_importer.import_fbx_to_project(raw_src, dst_root, tools_dir=cfg.tools_path)
        else:
            from .core import gltf_importer

            src = Path(raw_src).resolve()
            dst_root = Path(raw_out).resolve() if raw_out else cfg.project_path
            manifest = gltf_importer.import_glb_to_project(src, dst_root)
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        return 0
    if cmd == "import-fbx":
        from .core import fbx_importer

        src_raw = args.fbx_path
        out_raw = str(getattr(args, "out", "") or "").strip()
        scale_opt = str(getattr(args, "scale", "auto") or "auto")
        vat_chk = bool(getattr(args, "bake_vat_check", False))
        if out_raw and out_raw.lower().endswith(".glb"):
            manifest = fbx_importer.convert_fbx_file_to_glb(
                src_raw,
                out_raw,
                scale=scale_opt,
                bake_vat_check=vat_chk,
                tools_dir=cfg.tools_path,
            )
        else:
            dst_root = out_raw if out_raw else cfg.project_path
            manifest = fbx_importer.import_fbx_to_project(
                src_raw,
                dst_root,
                scale=scale_opt,
                bake_vat_check=vat_chk,
                tools_dir=cfg.tools_path,
            )
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
        vc = manifest.get("vat_check")
        if vat_chk and isinstance(vc, dict) and vc.get("available"):
            if not (vc.get("parsed") and vc.get("vat_bake_ok")):
                return 2
        return 0
    if cmd == "desync-diff":
        from .core.desync_diagnoser import diagnose_desync_snapshots, load_snapshot_file

        snap_a = load_snapshot_file(Path(args.host_json))
        snap_b = load_snapshot_file(Path(args.client_json))
        report = diagnose_desync_snapshots(snap_a, snap_b)
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0 if not report.diverged else 2

    if cmd == "terrain-mcp":
        from .terrain_editor.ai_bridge import run_terrain_mcp_stdio

        return run_terrain_mcp_stdio(cfg, port=int(args.port))

    if cmd == "terrain-ai":
        from .terrain_editor.ai_bridge import _handle_semantic_design_tool, call_terrain_ai

        if args.action == "design-schema":
            res = _handle_semantic_design_tool(cfg, "terrain_design_schema", {})
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0
        if args.action == "design-compile":
            dp: Dict[str, Any] = {
                "design_file": args.ops_file,
                "preview_out": args.out,
                "apply_to_map": not bool(args.no_save),
            }
            if args.ops_json:
                dp["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_compile", dp)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-prompt":
            res = _handle_semantic_design_tool(cfg, "terrain_design_from_prompt", {
                "prompt": args.prompt,
                "preview_out": args.out,
                "save_design": not bool(args.no_save),
            })
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-autofix":
            dp_fix: Dict[str, Any] = {"design_file": args.ops_file, "save_design": not bool(args.no_save)}
            if args.ops_json:
                dp_fix["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_autofix", dp_fix)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-inspect-pack":
            dp_pk: Dict[str, Any] = {"design_file": args.ops_file, "out_dir": args.out}
            if args.ops_json:
                dp_pk["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_inspect_pack", dp_pk)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-rollback":
            res = _handle_semantic_design_tool(cfg, "terrain_design_rollback", {
                "list_only": bool(args.no_save),
                "snapshot_id": args.snapshot_id,
            })
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-auto-roads":
            dp_rd: Dict[str, Any] = {"design_file": args.ops_file, "save_design": not bool(args.no_save)}
            if args.ops_json:
                dp_rd["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_auto_roads", dp_rd)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-extract":
            res = _handle_semantic_design_tool(cfg, "terrain_design_extract_from_map", {
                "save_design": not bool(args.no_save),
            })
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-patch":
            dp_pt: Dict[str, Any] = {
                "design_file": args.ops_file,
                "instruction": args.prompt,
                "save_design": not bool(args.no_save),
            }
            if args.ops_json:
                dp_pt["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_patch", dp_pt)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1
        if args.action == "design-export-py":
            dp_py: Dict[str, Any] = {"design_file": args.ops_file, "out_py": args.out}
            if args.ops_json:
                dp_py["design"] = json.loads(args.ops_json)
            res = _handle_semantic_design_tool(cfg, "terrain_design_export_py", dp_py)
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok", True) else 1

        act_map = {"status": "health", "apply": "ops"}
        action = act_map.get(args.action, args.action)
        payload: Dict[str, Any] = {}
        if action == "scene":
            payload["grid"] = int(args.grid)
        elif action == "catalog":
            payload.update({"kind": args.kind, "q": args.q, "limit": int(args.limit)})
        elif action == "snapshot":
            payload.update({"mode": args.mode, "pathing_overlay": args.pathing, "out_path": args.out})
        elif action == "camera":
            if args.x is not None:
                payload["x"] = args.x
            if args.y is not None:
                payload["y"] = args.y
            if args.distance is not None:
                payload["distance"] = args.distance
            if args.yaw is not None:
                payload["yaw_deg"] = args.yaw
            if args.pitch is not None:
                payload["pitch_deg"] = args.pitch
        elif action == "ops":
            raw_obj: Any = None
            if args.ops_file:
                raw_obj = json.loads(Path(args.ops_file).read_text(encoding="utf-8"))
            elif args.ops_json:
                raw_obj = json.loads(args.ops_json)
            else:
                raw_text = sys.stdin.read().strip()
                if raw_text:
                    raw_obj = json.loads(raw_text)
            if isinstance(raw_obj, list):
                payload["ops"] = raw_obj
            elif isinstance(raw_obj, dict):
                payload.update(raw_obj)
            else:
                print(json.dumps({"ok": False, "error": "请通过 --ops-file / --ops-json / stdin 提供 ops JSON"}, ensure_ascii=False))
                return 1
            payload.setdefault("label", args.label)
            if args.no_save:
                payload["auto_save"] = False

        res = call_terrain_ai(cfg, action, payload, port=int(args.port), offline_only=bool(args.offline))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok", True) else 1

    parser.print_help()
    return 0
