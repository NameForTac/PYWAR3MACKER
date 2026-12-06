"""命令行入口：支持所有自动化流程的脚本化调用。"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import List, Optional

from . import __version__
from .checker import run_env_check, run_gg_check
from .config import load_config, save_config
from .path_sync import sync_all_paths
from .project_meta import ProjectMeta, load_project_meta
from .runner import (
    build_release,
    convert_map,
    init_new_project,
    kill_war3,
    open_ydwe,
    open_ydwe_config,
    pack_venv_dll,
    run_parse_tables,
    run_sync_assets,
    smart_run_map,
    sync_map_meta,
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

    sub.add_parser("check", help="执行环境、工具链与路径体检")
    sub.add_parser("gg-check", help="扫描 trigger/ 中的 .gg_* 预放置变量")

    p_sync = sub.add_parser("sync", help="同步 pyvenv.cfg、debug.py 与 war3map.py 路径")
    p_sync.add_argument("--dry-run", action="store_true", help="仅预览变更，不写入文件")

    sub.add_parser("config", help="打开 YDWEConfig 配置魔兽路径")
    p_edit = sub.add_parser("edit", help="用 YDWE 打开当前地图")
    p_edit.add_argument("--empty", action="store_true", help="打开空编辑器")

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

    sub.add_parser("verify-pack", help="校验 PakCrate 分发包完整性")
    sub.add_parser("pack", help="打包 .venv-3.14.3 为 dist/resources.dll")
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

    return parser


def run_cli(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    cfg = load_config()
    if args.project:
        cfg.project_dir = str(Path(args.project).resolve())
    if args.tools:
        cfg.tools_dir = str(Path(args.tools).resolve())
    if args.map_name:
        cfg.map_name = args.map_name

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

    if cmd == "gg-check":
        rep = run_gg_check(cfg)
        print(f"trigger/ 中共引用 {len(rep.referenced_vars)} 个 .gg_* 变量")
        if not rep.lni_available:
            print("[WARN] 尚未生成 Lni 目录，无法比对地图内定义。请先执行: war3py lni")
            return 0
        print(f"已匹配定义: {len(rep.defined_vars)} 个 | 疑似未引用/缺失: {len(rep.missing_vars)} 个")
        for v in rep.missing_vars:
            print(f"  - {v}")
        return 0

    if cmd == "sync":
        for line in sync_all_paths(cfg, dry_run=args.dry_run):
            print(line)
        if not args.dry_run:
            save_config(cfg)
        return 0

    if cmd == "config":
        return 0 if open_ydwe_config(cfg) else 1
    if cmd == "edit":
        return 0 if open_ydwe(cfg, with_map=not args.empty) else 1
    if cmd in ("lni", "obj", "slk"):
        return convert_map(cfg, cmd)
    if cmd == "run":
        return 0 if smart_run_map(cfg, player_count=max(1, int(args.players or 1))) else 1
    if cmd == "kill-war3":
        kill_war3()
        return 0
    if cmd == "verify-pack":
        return verify_pakcrate(cfg)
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
        return 0 if init_new_project(Path(args.target_dir), args.name, cfg.project_path, cfg=cfg, custom_w3x=custom_w3x) else 1

    parser.print_help()
    return 0
