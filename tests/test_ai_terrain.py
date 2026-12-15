# -*- coding: utf-8 -*-
"""War3Py Studio「🧠 AI 地形设计器」声明式语义编译器、质检评分、回滚、MCP/CLI 与 Qt 界面回归测试。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

from war3py_studio.ai_terrain import (
    BIOME_THEMES,
    BUILTIN_TERRAIN_TEMPLATES,
    PRESET_LABELS,
    SYMMETRY_MODES,
    TERRAIN_STYLES,
    WAR3_WEATHER_PRESETS,
    apply_compiled_to_map_dir,
    auto_optimize_terrain_design,
    build_ai_design_prompt,
    compare_compiled_results,
    compile_terrain_design,
    create_blank_w3e,
    create_terrain_template,
    diff_terrain_designs,
    expand_symmetric_design,
    export_inspection_package,
    export_level_logic_scaffold,
    extract_design_from_map,
    generate_design_from_prompt,
    generate_design_variants,
    has_rollback_snapshot,
    list_rollback_snapshots,
    load_map_base_context,
    load_terrain_design_file,
    make_corridor,
    make_landmark,
    make_zone,
    normalize_terrain_design,
    patch_design_from_instruction,
    render_ab_diff_image,
    render_design_preview_png_bytes,
    rollback_map_snapshot,
    save_terrain_design_file,
    synthesize_road_network,
)
from war3py_studio.cli import build_parser
from war3py_studio.config import StudioConfig
from war3py_studio.terrain_editor.ai_bridge import handle_mcp_request
from war3py_studio.terrain_editor.store import load_w3e, save_w3e


class AITerrainEngineTests(unittest.TestCase):
    def test_all_templates_and_themes_compile_and_render(self) -> None:
        """验证全部 6 套专业模板与 6 大生态主题均能无错编译、满分连通并输出 3 种战略预览图。"""
        for tk in BUILTIN_TERRAIN_TEMPLATES:
            doc = create_terrain_template(tk, f"tpl_{tk}", tk)
            compiled = compile_terrain_design(doc)
            self.assertGreaterEqual(compiled.report.score, 85, (tk, compiled.report.to_dict()))
            for mode in ("terrain", "pathing", "elevation"):
                png = render_design_preview_png_bytes(compiled, mode=mode, size=192)
                self.assertTrue(png.startswith(b"\x89PNG"))
                self.assertGreater(len(png), 500)

        for theme_key in BIOME_THEMES:
            doc = create_terrain_template("defense_citadel", f"th_{theme_key}")
            doc["theme"] = theme_key
            compiled = compile_terrain_design(doc)
            self.assertEqual(compiled.report.score, 100, (theme_key, compiled.report.to_dict()))

    def test_symmetry_expansion_and_quad_player_spawns(self) -> None:
        """验证 5 种对称模式展开准确，quad 四象限对称自动生成 4 玩家出生点 (0/1/2/3)。"""
        for sym in SYMMETRY_MODES:
            doc = create_terrain_template("blank_semantic", f"sym_{sym}")
            doc["symmetry"] = sym
            doc["zones"] = [make_zone(zone_id="c1", name="营地", role="base", x=0.2, y=0.2, symmetric=True)]
            doc["landmarks"] = [make_landmark(landmark_id="sp", name="出生点", kind="spawn_point", x=0.18, y=0.18, owner=0, symmetric=True)]
            ez, _ec, el = expand_symmetric_design(doc)
            expected = {"none": 1, "mirror_x": 2, "mirror_y": 2, "diagonal": 2, "quad": 4}[sym]
            self.assertEqual(len(ez), expected, sym)
            self.assertEqual(len(el), expected, sym)
            if sym == "quad":
                self.assertEqual([lm["owner"] for lm in el], [0, 1, 2, 3])

    def test_disconnected_cliff_detected_by_bfs_audit_and_fixed_by_road_ramps(self) -> None:
        """验证悬崖孤岛会被 BFS 质检精准检出断路，加路并开启自动坡道后连通恢复满分。"""
        doc = {
            "id": "cliff_audit",
            "name": "高台连通性验证",
            "theme": "barrens_canyon",
            "symmetry": "none",
            "zones": [
                make_zone(zone_id="low", name="低地营地", role="base", x=0.25, y=0.5, radius=0.12, elevation=0),
                make_zone(zone_id="high", name="二阶高台Boss", role="boss_lair", x=0.75, y=0.5, radius=0.12, elevation=2),
            ],
            "corridors": [],
            "landmarks": [make_landmark(kind="spawn_point", x=0.25, y=0.5, owner=0)],
            "rules": {"auto_ramps": False, "connect_zones": [["low", "high"]]},
        }
        res_broken = compile_terrain_design(doc)
        self.assertEqual(res_broken.report.stats["connected_pairs"], 0)
        self.assertTrue(any(i.level == "error" and "连通性断裂" in i.message for i in res_broken.report.issues))

        doc["corridors"] = [make_corridor(name="登山大道", kind="road", from_zone="low", to_zone="high", width_tiles=4.5)]
        doc["rules"]["auto_ramps"] = True
        res_fixed = compile_terrain_design(doc)
        self.assertEqual(res_fixed.report.stats["connected_pairs"], 1)
        self.assertGreater(res_fixed.report.stats["ramp_cells"], 0)
        self.assertGreaterEqual(res_fixed.report.score, 92)

    def test_apply_to_map_and_lossless_rollback_plus_mcp_and_cli(self) -> None:
        """验证审批写入地图与无损快照回滚、.terrain.json 读写、MCP 三大语义工具与 CLI 解析。"""
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "proj"
            lni_dir = proj / "dist" / "maps" / "demo"
            map_dir = lni_dir / "map"
            map_dir.mkdir(parents=True)
            (proj / "src").mkdir(parents=True)

            # 写入原始平坦底图
            orig_w3e = create_blank_w3e(48, "lordaeron_meadow")
            orig_w3e_path = map_dir / "war3map.w3e"
            save_w3e(orig_w3e_path, orig_w3e)
            orig_bytes = orig_w3e_path.read_bytes()

            # 1) 文件持久化与提示词生成
            doc = create_terrain_template("moba_3lane_sym", "moba_v1", "MOBA 方案")
            dpath = proj / "src" / "terrain_designs" / "moba_v1.terrain.json"
            save_terrain_design_file(dpath, doc)
            reloaded = load_terrain_design_file(dpath)
            self.assertEqual(reloaded["symmetry"], "diagonal")
            prompt = build_ai_design_prompt(reloaded, target_file=dpath)
            self.assertIn("moba_v1.terrain.json", prompt)
            self.assertIn("diagonal", prompt)

            # 2) 审批写入与回滚
            compiled = compile_terrain_design(reloaded, base_w3e=orig_w3e)
            apply_compiled_to_map_dir(compiled, lni_dir, project_root=proj, backup_for_rollback=True)
            self.assertTrue(has_rollback_snapshot(lni_dir))
            self.assertNotEqual(orig_w3e_path.read_bytes(), orig_bytes)
            self.assertTrue((map_dir / "war3map.doo").is_file())
            self.assertTrue((map_dir / "war3mapUnits.doo").is_file())
            self.assertTrue((map_dir / "war3map.w3r").is_file())

            ok_rb, _msg = rollback_map_snapshot(lni_dir, project_root=proj)
            self.assertTrue(ok_rb)
            self.assertEqual(orig_w3e_path.read_bytes(), orig_bytes)
            restored_w3e = load_w3e(orig_w3e_path)
            self.assertEqual(restored_w3e.grid_w, orig_w3e.grid_w)

            # 3) MCP JSON-RPC 工具全链路校验
            cfg = StudioConfig(project_dir=str(proj), map_name="demo")
            list_resp = handle_mcp_request(cfg, 15680, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            tool_names = {t["name"] for t in list_resp["result"]["tools"]}
            self.assertIn("terrain_design_schema", tool_names)
            self.assertIn("terrain_design_create_template", tool_names)
            self.assertIn("terrain_design_compile", tool_names)

            r_schema = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "terrain_design_schema", "arguments": {}}},
            )
            schema_data = json.loads(r_schema["result"]["content"][0]["text"])
            self.assertTrue(schema_data["ok"])
            self.assertIn("lordaeron_meadow", schema_data["themes"])

            r_tpl = handle_mcp_request(
                cfg, 15680,
                {
                    "jsonrpc": "2.0", "id": 3, "method": "tools/call",
                    "params": {"name": "terrain_design_create_template", "arguments": {"template": "arena_4p_sym", "design_id": "mcp_arena"}},
                },
            )
            tpl_data = json.loads(r_tpl["result"]["content"][0]["text"])
            self.assertTrue(tpl_data["ok"])
            self.assertTrue(Path(tpl_data["design_file"]).is_file())

            out_png = Path(td) / "mcp_prev.png"
            r_comp = handle_mcp_request(
                cfg, 15680,
                {
                    "jsonrpc": "2.0", "id": 4, "method": "tools/call",
                    "params": {
                        "name": "terrain_design_compile",
                        "arguments": {"design_file": tpl_data["design_file"], "preview_out": str(out_png), "apply_to_map": True},
                    },
                },
            )
            comp_data = json.loads(r_comp["result"]["content"][0]["text"])
            self.assertTrue(comp_data["ok"] and comp_data["applied_to_map"])
            self.assertTrue(out_png.is_file())
            self.assertGreaterEqual(comp_data["report"]["score"], 90)

            # 4) CLI 参数解析校验
            parser = build_parser()
            for act in (
                "design-schema", "design-compile", "design-prompt", "design-autofix",
                "design-inspect-pack", "design-rollback", "design-auto-roads", "design-extract",
                "design-patch", "design-export-py",
            ):
                ns = parser.parse_args(["terrain-ai", act, "--ops-file", str(dpath), "--no-save", "--prompt", "雪地MOBA"])
                self.assertEqual(ns.command, "terrain-ai")
                self.assertEqual(ns.action, act)

    def test_blizzard_ramps_polygons_units_presets_and_tileset_sync(self) -> None:
        """验证暴雪 1.27a 合法 6 顶点斜坡、多边形分区、分区单位编队刷兵、子生态覆写、全部 12 预设与主题纹理槽同步。"""
        # 1) 所有 12 套预设均能产出装饰物且斜坡零破损、无装饰物落于斜坡上
        doc = {
            "id": "poly_unit_rich",
            "name": "多边形与编队综合验证",
            "theme": "northrend_glacier",
            "symmetry": "mirror_x",
            "macro": {"seed": 42, "base_layer": 2, "relief_amplitude": 40.0, "edge_mountain_border": True, "ambient_forest_density": 0.2},
            "zones": [
                make_zone(
                    zone_id="poly_base",
                    name="六边棱堡",
                    role="base",
                    shape="polygon",
                    points=[[0.14, 0.42], [0.26, 0.38], [0.32, 0.50], [0.26, 0.62], [0.14, 0.58]],
                    elevation=1,
                    height_offset=45.0,
                    biome_override="dalaran_citadel",
                    preset="town_square",
                    units=[
                        {"type_id": "hfoo", "owner": 0, "count": 4, "formation": "grid", "radius": 180.0},
                        {"type_id": "ngnv", "owner": 12, "count": 3, "formation": "line", "radius": 220.0},
                    ],
                    symmetric=True,
                ),
                make_zone(
                    zone_id="mid_throne",
                    name="中央王座",
                    role="boss_lair",
                    shape="circle",
                    x=0.5,
                    y=0.5,
                    radius=0.11,
                    elevation=0,
                    preset="boss_throne",
                    units=[{"type_id": "nadr", "owner": 12, "count": 1, "formation": "ring"}],
                    symmetric=False,
                ),
            ],
            "corridors": [
                make_corridor(name="堡垒大道", kind="road", from_zone="poly_base", to_zone="mid_throne", width_tiles=4.4, lining="torches", symmetric=True),
            ],
            "landmarks": [
                make_landmark(name="玩家出生点", kind="spawn_point", x=0.20, y=0.50, owner=0, symmetric=True),
            ],
            "rules": {
                "auto_ramps": True,
                "keep_roads_clear": True,
                "auto_fix_pathing": True,
                "sync_theme_tileset": True,
                "connect_zones": [["poly_base", "mid_throne"]],
            },
        }
        # 使用仅含单一纹理的底图，检验 sync_theme_tileset 自动补齐雪地纹理 Wsnw
        minimal_w3e = create_blank_w3e(64, "lordaeron_meadow")
        minimal_w3e.ground_tiles = ["Ldrt"]
        res = compile_terrain_design(doc, base_w3e=minimal_w3e)
        self.assertIn("Wsnw", res.w3e.ground_tiles)
        self.assertEqual(res.w3e.sanitize_ramps(), 0)
        self.assertGreater(res.report.stats["ramp_cells"], 0)
        self.assertEqual(res.report.stats["connected_pairs"], 1)
        # 4×2 步兵(玩家0与玩家1) + 3×2 中立野怪(玩家12) + 1 Boss(玩家12) + 2 出生点 = 17
        hfoo_owners = sorted({u.player for u in res.units if u.type_id == "hfoo"})
        self.assertEqual(hfoo_owners, [0, 1])
        ngnv_owners = {u.player for u in res.units if u.type_id == "ngnv"}
        self.assertEqual(ngnv_owners, {12})
        # 确认没有任何装饰物落在斜坡格上
        for d in res.doodads:
            gx, gy = res.w3e.world_to_grid(d.x, d.y)
            ix, iy = max(0, min(res.w3e.grid_w - 1, int(round(gx)))), max(0, min(res.w3e.grid_h - 1, int(round(gy))))
            self.assertFalse(res.w3e.has_ramp(ix, iy), f"装饰物 {d.type_id} 不应落在斜坡上")

        # 2) 验证 PRESET_LABELS 中所有非 none 预设均已注册且可正确放置
        self.assertGreaterEqual(len(PRESET_LABELS), 13)
        for pk in PRESET_LABELS:
            if pk == "none":
                continue
            d_p = create_terrain_template("blank_semantic", f"pre_{pk}")
            d_p["zones"][0]["preset"] = pk
            r_p = compile_terrain_design(d_p, default_grid_cells=48)
            self.assertGreater(len(r_p.doodads), 0, pk)

    def test_smart_autofix_prompt_gen_ab_diff_multisnap_and_new_mcp_tools(self) -> None:
        """验证智能修复、一句话语义生成、A/B 差异图、质检包、多版本快照回滚及 4 个新增 MCP 工具。"""
        # 1) 智能修复断联地图（双层悬崖 + 宽河道 + 无出生点）
        broken_doc = {
            "id": "broken_island",
            "name": "断联孤岛",
            "theme": "dungeon_volcano",
            "zones": [
                make_zone(zone_id="z_west", name="西岸基地", role="base", x=0.2, y=0.5, elevation=2),
                make_zone(zone_id="z_east", name="东岸巢穴", role="boss_lair", x=0.8, y=0.5, elevation=0),
            ],
            "corridors": [
                make_corridor(name="熔岩大河", kind="river", waypoints=[[0.5, 0.08], [0.5, 0.92]], width_tiles=4.5),
            ],
            "landmarks": [],
            "rules": {"auto_ramps": False, "connect_zones": [["z_west", "z_east"]]},
        }
        fixed_doc, before_rep, after_rep, acts = auto_optimize_terrain_design(broken_doc)
        self.assertLess(before_rep.score, 75)
        self.assertGreaterEqual(after_rep.score, 95)
        self.assertGreater(len(acts), 0)

        # 2) 一句话自然语言语义生成
        for prompt_text, exp_theme in (
            ("对称雪地MOBA，中间河道，四角野区，巨石阵", "northrend_glacier"),
            ("熔岩深渊Boss防守图，东侧墓园西侧金矿", "dungeon_volcano"),
            ("4人沙漠对称乱斗竞技场，带绿洲和前哨", "barrens_canyon"),
            ("RPG灰谷开放冒险大陆，茂密森林无环山", "ashenvale_mystic"),
        ):
            gdoc, notes = generate_design_from_prompt(prompt_text)
            self.assertEqual(gdoc["theme"], exp_theme)
            self.assertGreater(len(notes), 0)
            comp = compile_terrain_design(gdoc)
            self.assertGreaterEqual(comp.report.score, 92, (prompt_text, comp.report.to_dict()))

        # 3) A/B 差异对比与视觉热力图 + 多版本快照 + 质检包 + 新 MCP 工具
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "proj"
            lni_dir = proj / "dist" / "maps" / "demo"
            (lni_dir / "map").mkdir(parents=True)
            (proj / "src").mkdir(parents=True)
            orig_w3e = create_blank_w3e(48, "lordaeron_meadow")
            save_w3e(lni_dir / "map" / "war3map.w3e", orig_w3e)
            orig_bytes = (lni_dir / "map" / "war3map.w3e").read_bytes()

            comp_a = compile_terrain_design(create_terrain_template("defense_citadel", "plan_a"), base_w3e=orig_w3e)
            comp_b = compile_terrain_design(create_terrain_template("moba_3lane_sym", "plan_b"), base_w3e=orig_w3e)
            delta = compare_compiled_results(comp_a, comp_b)
            self.assertGreater(delta["changed_cells_pct"], 5.0)
            diff_im = render_ab_diff_image(comp_a, comp_b, size=256)
            self.assertEqual(diff_im.size, (256, 256))

            # 连续写入两次产生 2 份历史快照，再指定回滚到第一份（原始底图）
            res1 = apply_compiled_to_map_dir(comp_a, lni_dir, project_root=proj, backup_for_rollback=True)
            res2 = apply_compiled_to_map_dir(comp_b, lni_dir, project_root=proj, backup_for_rollback=True)
            snaps = list_rollback_snapshots(lni_dir)
            self.assertGreaterEqual(len(snaps), 2)
            ok_rb, _ = rollback_map_snapshot(lni_dir, snapshot_id=res1["snapshot_id"], project_root=proj)
            self.assertTrue(ok_rb)
            self.assertEqual((lni_dir / "map" / "war3map.w3e").read_bytes(), orig_bytes)

            # 导出多视角质检包
            pack_dir = Path(td) / "inspect_pack"
            pack_files = export_inspection_package(comp_a, pack_dir, size=256)
            for k in ("terrain_png", "pathing_png", "elevation_png", "report_json", "design_json"):
                self.assertTrue(Path(pack_files[k]).is_file(), k)

            # 4 个新增 MCP 工具闭环调用
            cfg = StudioConfig(project_dir=str(proj), map_name="demo")
            r_p = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "terrain_design_from_prompt", "arguments": {"prompt": "冰原防守圣殿，带矿脉和前哨", "design_id": "mcp_p1"}}},
            )
            p_data = json.loads(r_p["result"]["content"][0]["text"])
            self.assertTrue(p_data["ok"] and Path(p_data["preview_png"]).is_file())
            self.assertGreaterEqual(p_data["report"]["score"], 92)

            r_fix = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "terrain_design_autofix", "arguments": {"design": broken_doc, "save_design": False}}},
            )
            fix_data = json.loads(r_fix["result"]["content"][0]["text"])
            self.assertTrue(fix_data["ok"])
            self.assertGreaterEqual(fix_data["after_score"], 95)

            r_pk = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "terrain_design_inspect_pack", "arguments": {"design_file": p_data["design_file"], "out_dir": str(Path(td) / "mcp_pack"), "size": 256}}},
            )
            pk_data = json.loads(r_pk["result"]["content"][0]["text"])
            self.assertTrue(pk_data["ok"] and Path(pk_data["files"]["elevation_png"]).is_file())

            r_rb = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "terrain_design_rollback", "arguments": {"list_only": True}}},
            )
            rb_data = json.loads(r_rb["result"]["content"][0]["text"])
            self.assertTrue(rb_data["ok"] and len(rb_data["snapshots"]) >= 2)

    def test_adversarial_edge_cases_multi_size_and_real_map_dry_run(self) -> None:
        """压测畸形输入、超界坐标、32×32~192×192 多尺寸性能，以及真实示例地图 Lni 只读干跑编译。"""
        # 1) 畸形与极值输入容错
        weird = normalize_terrain_design({
            "id": "!!!@@@",
            "theme": "unknown_theme",
            "symmetry": "unknown_sym",
            "zones": [
                {"id": "dup", "x": -99.0, "y": 99.0, "radius": 9.9, "elevation": 99, "role": "bad_role"},
                {"id": "dup", "shape": "polygon", "points": [[0.1, 0.1]]},  # 少于 3 点自动回退
            ],
            "corridors": [{"from_zone": "missing", "to_zone": "also_missing"}],
        })
        r_weird = compile_terrain_design(weird, default_grid_cells=32)
        self.assertGreaterEqual(r_weird.report.score, 40)

        # 2) 大尺寸 192×192 NumPy 矢量化性能校验（应在 2.5 秒内完成）
        d_big = create_terrain_template("moba_3lane_sym", "big_192")
        r_big = compile_terrain_design(d_big, default_grid_cells=192)
        self.assertEqual(r_big.w3e.grid_w, 193)
        self.assertLess(r_big.report.stats["compile_ms"], 2500.0)
        self.assertEqual(r_big.report.score, 100)

        # 3) 若工作区存在真实示例地图 Lni 目录，则只读干跑编译 + 逆向提取闭环验证（不落盘改图）
        real_lni = STUDIO_ROOT.parent.parent / "examples" / "blueprint_arena_minigame" / "dist" / "maps" / "blueprint_arena_minigame"
        if (real_lni / "map" / "war3map.w3e").is_file():
            bw3e, bd, bu, br = load_map_base_context(real_lni)
            self.assertIsNotNone(bw3e)
            r_real = compile_terrain_design(create_terrain_template("defense_citadel"), base_w3e=bw3e, existing_doodads=bd, existing_units=bu, existing_regions=br)
            self.assertEqual(r_real.w3e.grid_w, bw3e.grid_w)
            self.assertEqual(r_real.w3e.sanitize_ramps(), 0)
            self.assertGreaterEqual(r_real.report.score, 95)

            # 逆向提取真实示例地图为语义方案并再编译（示例图本身为全平坦单区，应得 A 级且无错误，再经自动优化提升层次）
            ext_doc, ext_notes = extract_design_from_map(bw3e, doodads=bd, units=bu, regions=br, design_id="real_ext")
            self.assertGreater(len(ext_doc["zones"]), 0)
            self.assertGreater(len(ext_notes), 0)
            r_ext = compile_terrain_design(ext_doc, base_w3e=bw3e)
            self.assertGreaterEqual(r_ext.report.score, 80)
            self.assertFalse(any(i.level == "error" for i in r_ext.report.issues))
            _opt_ext, _b_ext, a_ext, _acts_ext = auto_optimize_terrain_design(ext_doc, base_w3e=bw3e)
            self.assertGreaterEqual(a_ext.score, r_ext.report.score)

    def test_round11_to_19_geology_mst_variants_extract_and_20_mcp_tools(self) -> None:
        """验证 4 种地质风貌、数学对称公平度、MST 路网合成、4 变体选优、8 大生态×10 套模板、地图逆向提取与 20 个 MCP 工具。"""
        self.assertGreaterEqual(len(BIOME_THEMES), 8)
        self.assertGreaterEqual(len(BUILTIN_TERRAIN_TEMPLATES), 10)
        self.assertEqual(set(TERRAIN_STYLES.keys()), {"classic", "ridged", "terraced", "archipelago"})

        # 1) 四象限群岛对称公平度必须 >= 95%（验证对称噪声折叠生效）
        arch_comp = compile_terrain_design(create_terrain_template("archipelago_islands", "arch_sym"))
        self.assertEqual(arch_comp.report.score, 100)
        self.assertGreaterEqual(arch_comp.report.stats["symmetry_balance_pct"], 95.0)
        self.assertGreater(arch_comp.report.stats["water_cells"], 200)

        # 2) 战术级安全审计：深水出生点 + 窄通道均会被精准检出
        hazard_doc = create_terrain_template("blank_semantic", "hazard_check")
        hazard_doc["zones"].append(make_zone(zone_id="hz_lake", name="深水湖", role="lake", x=0.25, y=0.25, radius=0.14))
        hazard_doc["landmarks"].append(make_landmark(name="落水单位", kind="spawn_point", x=0.25, y=0.25, owner=1))
        hazard_doc["corridors"].append(make_corridor(name="羊肠窄道", kind="road", waypoints=[[0.4, 0.5], [0.7, 0.5]], width_tiles=1.8))
        r_hz = compile_terrain_design(hazard_doc)
        self.assertGreaterEqual(r_hz.report.stats["unsafe_units"], 1)
        self.assertGreaterEqual(r_hz.report.stats["narrow_corridors"], 1)

        # 3) Kruskal MST 自动路网合成：5 个离散分区无道路 -> 一键合成连通网达 S 级
        iso_doc = {
            "id": "mst_test",
            "name": "离散五区",
            "theme": "felwood_corruption",
            "zones": [
                make_zone(zone_id="z1", name="中枢", role="base", x=0.5, y=0.5, elevation=1),
                make_zone(zone_id="z2", name="西北营", role="village", x=0.2, y=0.8, elevation=0),
                make_zone(zone_id="z3", name="东北巢", role="boss_lair", x=0.8, y=0.8, elevation=1),
                make_zone(zone_id="z4", name="西南林", role="forest", x=0.2, y=0.2, elevation=0),
                make_zone(zone_id="z5", name="东南坛", role="shrine", x=0.8, y=0.2, elevation=0),
            ],
            "corridors": [],
            "landmarks": [make_landmark(kind="spawn_point", x=0.5, y=0.5, owner=0)],
        }
        mst_doc, mst_notes = synthesize_road_network(iso_doc, add_loops=True)
        self.assertGreaterEqual(len(mst_doc["corridors"]), 5)
        self.assertGreater(len(mst_notes), 0)
        r_mst = compile_terrain_design(mst_doc)
        self.assertEqual(r_mst.report.stats["connected_pairs"], r_mst.report.stats["total_pairs"])
        self.assertGreaterEqual(r_mst.report.score, 95)

        # 4) 4 变体工坊排序与差异验证
        variants = generate_design_variants(create_terrain_template("hero_siege_lanes"), count=4, vary_style=True, vary_theme=True)
        self.assertEqual(len(variants), 4)
        self.assertGreaterEqual(variants[0].report.score, variants[-1].report.score)
        self.assertEqual(len({v.doc["macro"]["terrain_style"] for v in variants}), 4)

        # 5) 20 个 MCP 工具全量注册与新增 3 工具闭环调用
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "proj"
            lni_dir = proj / "dist" / "maps" / "demo"
            (lni_dir / "map").mkdir(parents=True)
            (proj / "src").mkdir(parents=True)
            base_c = compile_terrain_design(create_terrain_template("dungeon_raid_boss"))
            apply_compiled_to_map_dir(base_c, lni_dir, project_root=proj, backup_for_rollback=False)

            cfg = StudioConfig(project_dir=str(proj), map_name="demo")
            list_resp = handle_mcp_request(cfg, 15680, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertGreaterEqual(len(list_resp["result"]["tools"]), 20)

            r_roads = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "terrain_design_auto_roads", "arguments": {"design": iso_doc, "save_design": False}}},
            )
            self.assertTrue(json.loads(r_roads["result"]["content"][0]["text"])["ok"])

            r_vars = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "terrain_design_variants", "arguments": {"design": mst_doc, "count": 4}}},
            )
            vars_data = json.loads(r_vars["result"]["content"][0]["text"])
            self.assertTrue(vars_data["ok"] and len(vars_data["variants"]) == 4)

            r_ext = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "terrain_design_extract_from_map", "arguments": {"design_id": "mcp_ext"}}},
            )
            ext_data = json.loads(r_ext["result"]["content"][0]["text"])
            self.assertTrue(ext_data["ok"] and Path(ext_data["design_file"]).is_file())
            self.assertGreater(len(ext_data["design"]["zones"]), 0)

    def test_round21_to_29_orientation_weather_wpm_tactical_scaffold_diff_and_patch(self) -> None:
        """验证对称角度反射、生态天气写入 w3r、道路禁造 WPM 0x08、战术流线视图、Python 逻辑脚手架导出、结构 Diff、增量微调与 23 个 MCP 工具。"""
        # 1) 对称角度镜像反射
        sym_doc = create_terrain_template("blank_semantic", "ang_sym")
        sym_doc["symmetry"] = "mirror_x"
        sym_doc["zones"] = [make_zone(zone_id="z_l", name="左城门", role="base", x=0.2, y=0.5, preset="gate_fortress", preset_angle_deg=45.0, symmetric=True)]
        sym_doc["landmarks"] = [make_landmark(name="旗帜", kind="preset", x=0.25, y=0.5, angle_deg=30.0, symmetric=True)]
        ez, _ec, el = expand_symmetric_design(sym_doc)
        self.assertEqual([z["preset_angle_deg"] for z in ez], [45.0, 135.0])
        self.assertEqual([lm["angle_deg"] for lm in el], [30.0, 150.0])

        # 2) 天气氛围自动写入 MapRegion.weather_id（支持全局与子生态 biome_override）
        rpg_comp = compile_terrain_design(create_terrain_template("rpg_world_adventure", "rpg_w"))
        reg_by_name = {r.name: r for r in rpg_comp.regions}
        self.assertEqual(reg_by_name["远古冰封遗迹"].weather_id, "SNhs")
        self.assertEqual(reg_by_name["魔龙深渊巢穴"].weather_id, "FDgh")
        self.assertIn("SNhs", WAR3_WEATHER_PRESETS)

        # 3) 塔防道路禁造 WPM 0x08 与可建造占比审计
        td_comp = compile_terrain_design(create_terrain_template("tower_defense_maze", "td_wpm"))
        self.assertGreater(td_comp.report.stats["road_block_build_cells"], 20)
        self.assertGreater(td_comp.report.stats["buildable_ratio"], 0.25)
        self.assertIn(0x08, td_comp.w3e.wpm_override)

        # 4) 第 4 战术寻路流线视图 (tactical) + 4 视角质检包
        tac_png = render_design_preview_png_bytes(rpg_comp, mode="tactical", size=256)
        self.assertTrue(tac_png.startswith(b"\x89PNG"))
        with tempfile.TemporaryDirectory() as td:
            pack = export_inspection_package(rpg_comp, Path(td) / "pack4", size=256)
            self.assertTrue(Path(pack["tactical_png"]).is_file())

            # 5) 导出 Python 关卡逻辑坐标脚手架并 exec() 动态运行验证
            py_out = Path(td) / "terrain_layout_rpg.py"
            code = export_level_logic_scaffold(rpg_comp, py_out)
            self.assertTrue(py_out.is_file())
            ns_mod: dict = {}
            exec(compile(code, str(py_out), "exec"), ns_mod)
            self.assertIn("south_city", ns_mod["ZONES"])
            self.assertIn("r_city_vil", ns_mod["CORRIDOR_PATHS"])
            self.assertGreater(len(ns_mod["SPAWN_POINTS"]), 0)
            cx, cy = ns_mod["get_zone_center"]("south_city")
            self.assertIsInstance(cx, float)
            self.assertIsInstance(cy, float)

            # 6) 自然语言增量微调（不破坏现有布局）+ 结构语义 Diff
            base_doc = create_terrain_template("defense_citadel", "patch_base")
            orig_z_cnt = len(base_doc["zones"])
            patched_doc, p_notes = patch_design_from_instruction(base_doc, "换成诺森德雪地，开启暴雪，东北加个金矿，道路禁造")
            self.assertEqual(patched_doc["theme"], "northrend_glacier")
            self.assertEqual(patched_doc["atmosphere"]["weather_id"], "SNhs")
            self.assertTrue(patched_doc["rules"]["block_build_on_roads"])
            self.assertEqual(len(patched_doc["zones"]), orig_z_cnt + 1)
            self.assertGreater(len(p_notes), 3)

            sdiff = diff_terrain_designs(base_doc, patched_doc)
            self.assertTrue(len(sdiff["global_changes"]) >= 3)
            self.assertEqual(len(sdiff["zones_added"]), 1)

            # 7) 23 个 MCP 工具注册与新增 3 工具闭环调用
            proj = Path(td) / "proj"
            (proj / "src" / "trigger").mkdir(parents=True)
            cfg = StudioConfig(project_dir=str(proj), map_name="demo")
            tools_resp = handle_mcp_request(cfg, 15680, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            self.assertGreaterEqual(len(tools_resp["result"]["tools"]), 23)

            r_pt = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "terrain_design_patch", "arguments": {"design": base_doc, "instruction": "西北加个神坛，开启细雨", "save_design": False}}},
            )
            pt_data = json.loads(r_pt["result"]["content"][0]["text"])
            self.assertTrue(pt_data["ok"])
            self.assertEqual(pt_data["design"]["atmosphere"]["weather_id"], "RLlr")

            r_df = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "terrain_design_diff", "arguments": {"design_a": base_doc, "design_b": patched_doc}}},
            )
            df_data = json.loads(r_df["result"]["content"][0]["text"])
            self.assertTrue(df_data["ok"] and len(df_data["diff"]["zones_added"]) == 1)

            r_py = handle_mcp_request(
                cfg, 15680,
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "terrain_design_export_py", "arguments": {"design": patched_doc}}},
            )
            py_data = json.loads(r_py["result"]["content"][0]["text"])
            self.assertTrue(py_data["ok"] and Path(py_data["out_py"]).is_file())


class AITerrainQtSmokeTests(unittest.TestCase):
    def test_qt_ai_terrain_page_and_main_window_workflow(self) -> None:
        """离屏 Qt6 验收：主窗口「🧠 AI 地形设计器」标签页、增删拖拽、A/B 对比、JSON 应用、审批写入与回滚。"""
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from war3py_studio.qt_ui.ai_terrain_page import QtAITerrainDesignerPage
        from war3py_studio.qt_ui.main_window import War3PyMainWindow

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "proj"
            lni_dir = proj / "dist" / "maps" / "demo"
            (lni_dir / "map").mkdir(parents=True)
            (proj / "src").mkdir(parents=True)
            save_w3e(lni_dir / "map" / "war3map.w3e", create_blank_w3e(48))

            cfg = StudioConfig(project_dir=str(proj), map_name="demo")
            page = QtAITerrainDesignerPage(get_cfg=lambda: cfg)
            page.reload(force=True)
            app.processEvents()

            self.assertIsNotNone(page._last_compiled)
            self.assertGreaterEqual(page._last_compiled.report.score, 90)

            # 增删要素 + 锁定防误删 + 网格吸附 + Undo/Redo + 拖拽坐标更新 + 缩放柄
            z0_cnt = len(page._doc["zones"])
            nz = page.add_zone()
            self.assertEqual(len(page._doc["zones"]), z0_cnt + 1)
            page.chk_snap_grid.setChecked(True)
            page._on_zone_dragged(nz["id"], 0.33, 0.66)
            self.assertEqual(nz["x"], 0.35)
            page.chk_snap_grid.setChecked(False)
            page._on_zone_dragged(nz["id"], 0.33, 0.66)
            self.assertEqual(nz["x"], 0.33)
            page._on_zone_resized(nz["id"], 0.18, 0.18)
            self.assertEqual(nz["radius"], 0.18)
            nz["locked"] = True
            page.delete_selected()  # 锁定状态下不可误删
            self.assertEqual(len(page._doc["zones"]), z0_cnt + 1)
            nz["locked"] = False
            page.undo()
            self.assertEqual(len(page._doc["zones"]), z0_cnt)
            page.redo()
            self.assertEqual(len(page._doc["zones"]), z0_cnt + 1)
            page.delete_selected()
            self.assertEqual(len(page._doc["zones"]), z0_cnt)

            # 一句话语义速构栏 + 增量微调 + 战术流线视图 + MST 自动路网 + 4 变体选优 + 逻辑坐标导出 + 读图提取
            gdoc = page.generate_from_prompt_input("群岛海战沉没遗迹，四角据点")
            self.assertEqual(gdoc["theme"], "sunken_ruins")
            self.assertGreaterEqual(page._last_compiled.report.score, 95)
            pdoc, _pnotes = page.patch_from_prompt_input("开启大雨，东北加个Boss")
            self.assertEqual(pdoc["atmosphere"]["weather_id"], "RLhr")
            page._set_preview_mode("tactical")
            self.assertGreater(len(page.auto_synthesize_roads()), 0)
            vars_qt = page.refresh_variant_gallery()
            self.assertEqual(len(vars_qt), 4)
            self.assertTrue(page.adopt_variant(0))
            py_scaf = page.export_logic_scaffold_ui()
            self.assertIsNotNone(py_scaf)
            self.assertTrue(py_scaf.is_file())
            self.assertIsNotNone(page.extract_from_current_map())
            page.canvas_view.reset_zoom()

            # 保存 + 克隆 A/B 对比 + 差异高亮 + 导出质检包 + 采用方案 B + 提示词复制 + JSON 编辑应用
            self.assertTrue(page.save_now())
            clone_p = page.clone_for_ab_compare()
            self.assertIsNotNone(clone_p)
            self.assertIsNotNone(page._compare_compiled)
            page.chk_ab_diff.setChecked(True)
            app.processEvents()
            self.assertIn("Δ评分", page.lbl_ab_delta.text())
            pack_res = page.export_inspection_pack_ui(Path(td) / "qt_pack")
            self.assertIsNotNone(pack_res)
            self.assertTrue(Path(pack_res["terrain_png"]).is_file())
            page._adopt_compare_b()
            self.assertTrue(len(page.copy_ai_prompt()) > 100)
            self.assertTrue(page.apply_json_editor())

            # 审批写入地图 + 一键回滚
            self.assertTrue(page.approve_and_apply_to_map(silent=True))
            self.assertTrue(page.btn_rollback.isEnabled())
            self.assertTrue(page.rollback_last_apply(silent=True))

            page.close()
            page.deleteLater()
            app.processEvents()

            # 主窗口默认静默隐藏「🧠 AI 地形设计器」，仅在 WAR3PY_ENABLE_AI_TERRAIN=1 时展示并支持 3D 热推
            from war3py_studio import is_ai_terrain_enabled

            old_env = os.environ.pop("WAR3PY_ENABLE_AI_TERRAIN", None)
            try:
                self.assertFalse(is_ai_terrain_enabled())
                win_shelved = War3PyMainWindow(cfg)
                self.assertNotIn("ai_terrain", win_shelved._nav_btns)
                win_shelved.close()
                win_shelved.deleteLater()
                app.processEvents()

                os.environ["WAR3PY_ENABLE_AI_TERRAIN"] = "1"
                self.assertTrue(is_ai_terrain_enabled())
                win = War3PyMainWindow(cfg)
                self.assertIn("ai_terrain", win._nav_btns)
                win.switch_page("ai_terrain")
                app.processEvents()
                self.assertIn("ai_terrain", win._pages)
                ai_pg = win._pages["ai_terrain"]
                self.assertTrue(ai_pg.push_preview_to_3d())
                app.processEvents()
                self.assertEqual(win._active_page, "terrain")
                win.close()
                win.deleteLater()
                app.processEvents()
            finally:
                if old_env is None:
                    os.environ.pop("WAR3PY_ENABLE_AI_TERRAIN", None)
                else:
                    os.environ["WAR3PY_ENABLE_AI_TERRAIN"] = old_env


if __name__ == "__main__":
    unittest.main()
