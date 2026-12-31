"""War3Py Studio 核心自动化回归测试套件（W3E/WPM、群组变换、真实 MPQ SLK 校对、Qt6 界面零重叠）。"""

from __future__ import annotations

import ast
import sys
import tempfile
import unittest
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parents[1]
PKG_ROOT = STUDIO_ROOT / "war3py_studio"
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

import os
WAR3_DIR = Path(os.environ.get("WAR3_TEST_DIR", "")) if os.environ.get("WAR3_TEST_DIR") else Path("__war3_optional_not_configured__")


class TestCodebaseHygiene(unittest.TestCase):
    def test_all_python_files_parse_and_no_tkinter(self) -> None:
        py_files = sorted(PKG_ROOT.rglob("*.py"))
        self.assertGreaterEqual(len(py_files), 20)
        for p in py_files:
            txt = p.read_text(encoding="utf-8")
            ast.parse(txt, filename=str(p))
            self.assertNotIn("import tkinter", txt, f"Legacy tkinter found in {p}")
            self.assertNotIn("ImageTk", txt, f"Legacy ImageTk found in {p}")


class TestW3eAndWpm(unittest.TestCase):
    def test_w3e_wpm_override_roundtrip(self) -> None:
        from war3py_studio.terrain_editor.store import W3eMap, load_w3e, save_w3e

        gw, gh = 9, 9
        total = gw * gh
        w3e = W3eMap(
            version=11,
            tileset=b"L",
            custom_tileset=1,
            ground_tiles=["Ldrt", "Lgrs"],
            cliff_tiles=["CLdi", "CDsq"],
            grid_w=gw,
            grid_h=gh,
            center_x=-512.0,
            center_y=-512.0,
            ground_heights=[8192] * total,
            water_raws=[0x2000] * total,
            flags_and_texs=[0] * total,
            details=[0] * total,
            cliff_and_layers=[2] * total,
        )
        # 刷写 32x32 原生 WPM 阻挡 (0x0E 全阻挡, 0x04 仅禁飞, 0x00 强通)
        w3e.set_wpm_override(4, 4, 0x0E)
        w3e.set_wpm_override(5, 4, 0x04)
        w3e.set_wpm_override(6, 4, 0x00)
        with tempfile.TemporaryDirectory() as td:
            w3e_p = Path(td) / "war3map.w3e"
            wpm_p = Path(td) / "war3map.wpm"
            save_w3e(w3e_p, w3e, also_update_wpm=True)
            w2 = load_w3e(w3e_p)
            w2.load_wpm_overrides(wpm_p)
            grid = w2.build_wpm_grid(apply_override=True)
            pw = w2.wpm_w
            self.assertEqual(grid[4 * pw + 4], 0x0E)
            self.assertEqual(grid[4 * pw + 5], 0x04)
            self.assertEqual(grid[4 * pw + 6], 0x00)


class TestSceneTransforms(unittest.TestCase):
    def test_mirror_and_rotate(self) -> None:
        from war3py_studio.terrain_editor.scene_transforms import mirror_in_place, rotate_group
        from war3py_studio.terrain_editor.store import PlacedUnit, W3eMap

        gw, gh = 9, 9
        total = gw * gh
        w3e = W3eMap(
            version=11,
            tileset=b"L",
            custom_tileset=1,
            ground_tiles=["Ldrt"],
            cliff_tiles=["CLdi"],
            grid_w=gw,
            grid_h=gh,
            center_x=-512.0,
            center_y=-512.0,
            ground_heights=[8192] * total,
            water_raws=[0x2000] * total,
            flags_and_texs=[0] * total,
            details=[0] * total,
            cliff_and_layers=[2] * total,
        )
        u1 = PlacedUnit(type_id="hfoo", x=100.0, y=200.0, z=0.0, angle_deg=0.0, player=0)
        u2 = PlacedUnit(type_id="hfoo", x=300.0, y=200.0, z=0.0, angle_deg=90.0, player=0)
        mirror_in_place([u1, u2], "x", w3e, lambda _x, _y: 0.0)
        self.assertAlmostEqual(u1.x, 300.0, places=3)
        self.assertAlmostEqual(u2.x, 100.0, places=3)
        rotate_group([u1, u2], 90.0, w3e, lambda _x, _y: 0.0)
        self.assertAlmostEqual(u1.y, 300.0, places=2)


class TestRealWar3MpqSlk(unittest.TestCase):
    @unittest.skipUnless(WAR3_DIR.is_dir(), "War3 1.27a client not installed")
    def test_mpq_slk_integrity_and_isolation(self) -> None:
        from war3py_studio.terrain_editor.mdx_renderer import War3AssetLoader

        loader = War3AssetLoader()
        loader.configure(WAR3_DIR, None, None)
        self.assertEqual(len(loader.get_cliff_slk()), 36)
        terrain_slk = loader.get_terrain_slk()
        self.assertEqual(len(terrain_slk), 177)
        # 校对内置地表表与快捷预设 100% 合法存在于真实 Terrain.slk 且路径一致
        from war3py_studio.qt_ui.terrain_dialogs import GROUND_QUICK_PRESETS
        from war3py_studio.qt_ui.terrain_gl import _TILE_CODE_TO_BLP

        for k, v in _TILE_CODE_TO_BLP.items():
            if not k.startswith("__"):
                self.assertIn(k, terrain_slk, f"Invalid tile code in _TILE_CODE_TO_BLP: {k}")
                self.assertEqual(terrain_slk[k].lower(), v.lower())
        for code, _name, rel in GROUND_QUICK_PRESETS:
            self.assertIn(code, terrain_slk, f"Invalid preset tile code: {code}")
            self.assertEqual(terrain_slk[code].lower(), rel.lower())
        units = loader.get_unit_slk()
        doods = loader.get_doodad_catalog()
        self.assertEqual(len(units), 836)
        self.assertEqual(len(doods), 716)
        self.assertEqual(units["Hamg"]["name"], "大魔法师")
        self.assertEqual(doods["APms"]["name"], "蘑菇")
        self.assertEqual(doods["ATtr"]["path_tex"], r"PathTextures\4x4Default.tga")
        # 验证 BLP1 纹理真实解码（防止缺依赖导致全图白模/纯色）
        img = loader.load_blp(r"TerrainArt\LordaeronSummer\Lords_Dirt.blp")
        self.assertIsNotNone(img)
        self.assertGreaterEqual(img.width, 256)
        self.assertEqual(img.mode, "RGBA")


class TestQtToolbarNoOverlap(unittest.TestCase):
    def test_top_bar_zero_overlap_and_9_pathing_modes(self) -> None:
        from PySide6.QtWidgets import QApplication, QWidget
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui import terrain_page as tp

        app = QApplication.instance() or QApplication([])
        PageCls = [v for k, v in vars(tp).items() if k.endswith("Page") and isinstance(v, type)][0]
        cfg = StudioConfig()
        page = PageCls(lambda: cfg, lambda _lvl, _msg: None)
        page.show()
        valid_modes = [
            page.cmb_pathing.itemData(i)
            for i in range(page.cmb_pathing.count())
            if page.cmb_pathing.itemData(i)
        ]
        self.assertEqual(len(valid_modes), 9)
        self.assertEqual(
            set(valid_modes),
            {"off", "basic", "wpm_fine", "buildable", "walk_only", "fly_only", "water_nav", "slope_heat", "blight_bound"},
        )
        # 快捷键 P 循环切换应跳过禁用分组标题，完整轮询全部 9 个模式并回到起点
        visited = []
        for _ in range(9):
            page._toggle_pathing()
            visited.append(page.cmb_pathing.currentData())
        self.assertEqual(len(visited), 9)
        self.assertEqual(set(visited), set(valid_modes))
        self.assertEqual(page.cmb_pathing.currentData(), "off")
        for w in (860, 1024, 1280, 1600):
            page.resize(w, 720)
            app.processEvents()
            for container in (page._brush_bar.parentWidget(), page._brush_bar, page.chk_autosync.parentWidget()):
                kids = [c for c in container.children() if isinstance(c, QWidget) and c.isVisible()]
                for i in range(len(kids)):
                    for j in range(i + 1, len(kids)):
                        self.assertFalse(
                            kids[i].geometry().intersects(kids[j].geometry()),
                            f"Overlap at width={w}: {kids[i]} vs {kids[j]}",
                        )
        page.close()


class TestW3PackAndJsonObjects(unittest.TestCase):
    def test_json_object_store_and_prebuilt_127a(self) -> None:
        from war3py_studio.object_editor.store import (
            ObjectEntry,
            load_base_templates,
            load_map_objects,
            migrate_lni_table_to_json,
            save_map_objects,
            unquote_lni_value,
        )

        tools_dir = STUDIO_ROOT.parent
        units_base = load_base_templates(tools_dir, "unit")
        self.assertIn("Hpal", units_base)
        self.assertIn("hfoo", units_base)

        # 验证可破坏物(247)与装饰物(469)100% 汉化（零 WESTRING_ 残留）且字段完整
        from war3py_studio.object_editor.store import COMMON_FIELDS, OBJECT_SUBCATEGORIES

        dest_base = load_base_templates(tools_dir, "destructable")
        dood_base = load_base_templates(tools_dir, "doodad")
        self.assertEqual(len(dest_base), 247)
        self.assertEqual(len(dood_base), 469)
        self.assertEqual(
            [oid for oid, d in dest_base.items() if str(d.get("name", "")).upper().startswith("WESTRING_")],
            [],
        )
        self.assertEqual(
            [oid for oid, d in dood_base.items() if str(d.get("name", "")).upper().startswith("WESTRING_")],
            [],
        )
        self.assertEqual(dest_base["ATg1"]["name"], "恶魔之门")
        self.assertEqual(dest_base["ATg1"]["editorsuffix"], "(水平)")
        self.assertIn("pathtex", dest_base["ATg1"])
        self.assertIn("category", dest_base["ATg1"])
        self.assertIn("minscale", dest_base["ATg1"])
        self.assertIn("国王的王座", dest_base["XOk1"]["name"])
        self.assertEqual(dood_base["AObd"]["name"], "鸟")
        self.assertIn("defscale", dood_base["AObd"])
        self.assertIn("category", dood_base["AObd"])
        self.assertIn("numvar", dood_base["AObd"])
        self.assertGreaterEqual(len(COMMON_FIELDS["destructable"]), 50)
        self.assertGreaterEqual(len(COMMON_FIELDS["doodad"]), 34)

        # 验证 Qt 物编页子分类筛选不拆字、新建模板弹窗不截断在 150 条且全汉化
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.object_page import QtObjectEditorPage, _NewObjectDialog

        _app = QApplication.instance() or QApplication([])
        dlg_dest = _NewObjectDialog(None, "destructable", dest_base, set())
        self.assertEqual(dlg_dest.lst.count(), 247)
        self.assertIn("恶魔之门 (水平)", dlg_dest.lst.item(0).text())
        dlg_dest.close()

        dlg_dood = _NewObjectDialog(None, "doodad", dood_base, set())
        self.assertEqual(dlg_dood.lst.count(), 469)
        self.assertNotIn("WESTRING_", dlg_dood.lst.item(0).text())
        dlg_dood.close()

        cfg = StudioConfig(tools_dir=str(tools_dir))
        opage = QtObjectEditorPage(lambda: cfg, lambda _l, _m: None)
        opage._cat_key = "destructable"
        opage._base_templates["destructable"] = dest_base
        opage._entries["destructable"] = [
            ObjectEntry(obj_id="B001", fields={"_parent": '"ATg1"', "hp": "999", "pathtex": '"PathTextures\\\\Gate1Path.tga"'})
        ]
        opage._refresh_subcat_combo()
        combo_items = [opage.cmb_subcat.itemText(i) for i in range(opage.cmb_subcat.count())]
        self.assertEqual(combo_items, list(OBJECT_SUBCATEGORIES["destructable"]))
        opage._refresh_list()
        self.assertEqual(opage.obj_tree.topLevelItemCount(), 1)
        self.assertIn("恶魔之门", opage.obj_tree.topLevelItem(0).text(1))
        # 验证大小写不敏感读取解包的小写 hp/pathtex 字段
        self.assertIn("HP", opage._field_badges)
        self.assertEqual(opage._field_badges["HP"].text(), "已修改")
        self.assertEqual(opage._field_editors["HP"].text(), "999")
        opage.close()

        with tempfile.TemporaryDirectory(prefix="w3json_中文_") as td:
            mdir = Path(td)
            entry = ObjectEntry(
                obj_id="H001",
                fields={
                    "_parent": '"Hpal"',
                    "Name": '"测试圣骑士"',
                    "HP": "1500",
                    "spd": "320",
                },
            )
            saved = save_map_objects(mdir, "unit", [entry])
            self.assertEqual(saved.name, "unit.json")
            loaded = load_map_objects(mdir, "unit")
            self.assertEqual(len(loaded), 1)
            self.assertEqual(loaded[0].obj_id, "H001")
            self.assertEqual(loaded[0].parent_id, "Hpal")
            self.assertEqual(unquote_lni_value(loaded[0].fields["Name"]), "测试圣骑士")
            self.assertEqual(unquote_lni_value(loaded[0].fields["HP"]), "1500")

            # 旧 table/item.ini 自动迁移为 objects/item.json
            tbl = mdir / "table"
            tbl.mkdir()
            (tbl / "item.ini").write_text('[I001]\n_parent = "ratf"\nName = "迁移测试物品"\ngoldcost = 250\n', encoding="utf-8")
            self.assertEqual(migrate_lni_table_to_json(mdir), 1)
            items = load_map_objects(mdir, "item")
            self.assertEqual(len(items), 1)
            self.assertEqual(unquote_lni_value(items[0].fields["Name"]), "迁移测试物品")

    def test_w3pack_end_to_end_chinese_path_and_object_edit(self) -> None:
        import shutil
        from war3py_studio.config import StudioConfig
        from war3py_studio.object_editor.store import (
            ObjectEntry,
            load_map_objects,
            save_map_objects,
            unquote_lni_value,
        )
        from war3py_studio.runner import convert_map

        tools_dir = STUDIO_ROOT.parent
        sample_w3x = tools_dir.parent / "Python作图6.26" / "dist" / "maps" / "pyprawn.w3x"
        if not ((tools_dir / "w3pack" / "w3pack.exe").is_file() and sample_w3x.is_file()):
            self.skipTest("w3pack.exe or sample pyprawn.w3x not available")

        with tempfile.TemporaryDirectory(prefix="w3pack_e2e_中文路径_") as td:
            proj = Path(td)
            maps_dir = proj / "dist" / "maps"
            maps_dir.mkdir(parents=True)
            shutil.copy2(sample_w3x, maps_dir / "testmap.w3x")

            cfg = StudioConfig(
                project_dir=str(proj),
                tools_dir=str(tools_dir),
                map_name="testmap",
            )
            logs: list[str] = []
            on_log = lambda lvl, msg: logs.append(f"[{lvl}] {msg}")

            # 1. 解包为 JSON 工程
            self.assertEqual(convert_map(cfg, "lni", on_log=on_log), 0)
            self.assertTrue((cfg.map_lni_dir / "objects" / "unit.json").is_file())

            # 2. 在 JSON 物编中新增一个自定义英雄并增量打包
            units = load_map_objects(cfg.map_lni_dir, "unit")
            units.append(
                ObjectEntry(
                    obj_id="H9Z9",
                    fields={"_parent": '"Hpal"', "name": '"W3Pack校验英雄"', "hp": "2026"},
                )
            )
            save_map_objects(cfg.map_lni_dir, "unit", units)
            self.assertEqual(convert_map(cfg, "obj", on_log=on_log), 0)
            self.assertEqual(convert_map(cfg, "release", on_log=on_log), 0)
            self.assertTrue(cfg.map_slk_path.is_file())

            # 3. 再次解包验证新增英雄完整保留在二进制 .w3u 中
            verify_dir = proj / "verify_unpack"
            import subprocess
            subprocess.run(
                [str(cfg.w3pack_exe), "unpack", str(cfg.map_w3x_path), str(verify_dir)],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            reloaded = {e.obj_id: e for e in load_map_objects(verify_dir, "unit")}
            self.assertIn("H9Z9", reloaded)
            self.assertEqual(unquote_lni_value(reloaded["H9Z9"].fields["name"]), "W3Pack校验英雄")
            self.assertEqual(unquote_lni_value(reloaded["H9Z9"].fields["hp"]), "2026")

    def test_w3i_binary_and_westrings_127a(self) -> None:
        from war3py_studio.object_editor.store import get_field_chinese_label
        from war3py_studio.project_meta import PlayerSlot, ProjectMeta, TeamSlot, apply_meta_to_lni
        from war3py_studio.w3i_binary import create_blank_w3i, dump_w3i_bytes, load_w3i, parse_w3i_bytes, save_w3i

        tools_dir = STUDIO_ROOT.parent
        # 1. 验证 westrings_127a.json 词典（常规字段 + 技能专属 DataA）
        self.assertTrue(bool(get_field_chinese_label(tools_dir, "unit", "hp")))
        self.assertTrue(bool(get_field_chinese_label(tools_dir, "ability", "dataa", parent_id="AHbz")))

        # 2. 验证 war3map.w3i v25 二进制创建、往返与 apply_meta_to_lni 直写
        with tempfile.TemporaryDirectory(prefix="w3i_中文测试_") as td:
            mdir = Path(td)
            w3i_path = mdir / "map" / "war3map.w3i"
            blank = create_blank_w3i("空白测试图", 64, 64)
            raw1 = dump_w3i_bytes(blank)
            self.assertEqual(raw1, dump_w3i_bytes(parse_w3i_bytes(raw1)))
            save_w3i(w3i_path, blank)

            meta = ProjectMeta(
                real_name="神话守城",
                version="2.1.003",
                author="测试作者",
                players="1-6",
                description="二进制 w3i 直写测试",
                custom_forces=True,
                player_slots=[
                    PlayerSlot(slot=0, name="勇者1", race=1, controller=1),
                    PlayerSlot(slot=1, name="勇者2", race=2, controller=1),
                    PlayerSlot(slot=2, name="怪物军团", race=3, controller=2),
                ],
                team_slots=[
                    TeamSlot(name="玩家联军", players=[1, 2], allied=True, share_vision=True),
                    TeamSlot(name="黑暗势力", players=[3], allied=True),
                ],
            )
            msg = apply_meta_to_lni(meta, mdir, include_version=True)
            self.assertIn("war3map.w3i", msg)

            w3i_after = load_w3i(w3i_path)
            self.assertEqual(w3i_after.map_name, "神话守城 v2.1.003")
            self.assertEqual(w3i_after.author, "测试作者")
            self.assertEqual(len(w3i_after.players), 3)
            self.assertEqual(w3i_after.players[0].name, "勇者1")
            self.assertEqual(len(w3i_after.forces), 2)
            self.assertEqual(w3i_after.forces[0].player_mask, 0b11)
            self.assertEqual(w3i_after.forces[1].player_mask, 0b100)

    def test_w3pack_prune_unused_objects_python_aware(self) -> None:
        import subprocess
        from war3py_studio.object_editor.store import ObjectEntry, load_map_objects, save_map_objects
        from war3py_studio.w3i_binary import create_blank_w3i, save_w3i

        w3pack_exe = STUDIO_ROOT.parent / "w3pack" / "w3pack.exe"
        if not w3pack_exe.is_file():
            self.skipTest("w3pack.exe not available")

        with tempfile.TemporaryDirectory(prefix="w3prune_中文_") as td:
            root = Path(td)
            mdir = root / "map_src"
            src_dir = root / "src"
            src_dir.mkdir(parents=True)
            save_w3i(mdir / "map" / "war3map.w3i", create_blank_w3i("裁剪测试图", 64, 64))
            (src_dir / "heroes.py").write_text('HERO_ID = "H9A1"\n', encoding="utf-8")

            # H9A1 被 Python 引用 -> 保留；A9A1 被 H9A1 的 abillist 传递引用 -> 保留；h9Z9 无人引用 -> 剔除
            save_map_objects(
                mdir,
                "unit",
                [
                    ObjectEntry("H9A1", {"_parent": '"Hpal"', "name": '"保留英雄"', "abillist": '"A9A1"'}),
                    ObjectEntry("h9Z9", {"_parent": '"hfoo"', "name": '"僵尸步兵"'}),
                ],
            )
            save_map_objects(
                mdir,
                "ability",
                [
                    ObjectEntry("A9A1", {"_parent": '"AHbz"', "name": '"英雄专属技能"'}),
                    ObjectEntry("A9Z9", {"_parent": '"AHbz"', "name": '"僵尸技能"'}),
                ],
            )

            out_w3x = root / "out_release.w3x"
            subprocess.run(
                [
                    str(w3pack_exe),
                    "pack",
                    str(mdir),
                    str(out_w3x),
                    "--mode",
                    "release",
                    "--prune-objects",
                    "--scan-dir",
                    str(src_dir),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )

            verify = root / "verify"
            subprocess.run([str(w3pack_exe), "unpack", str(out_w3x), str(verify)], check=True, stdout=subprocess.DEVNULL)
            unit_ids = {e.obj_id for e in load_map_objects(verify, "unit")}
            abil_ids = {e.obj_id for e in load_map_objects(verify, "ability")}
            self.assertIn("H9A1", unit_ids)
            self.assertNotIn("h9Z9", unit_ids)
            self.assertIn("A9A1", abil_ids)
            self.assertNotIn("A9Z9", abil_ids)

    def test_map_properties_dialog_roundtrip(self) -> None:
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.map_properties_dialog import MapPropertiesDialog
        from war3py_studio.w3i_binary import create_blank_w3i, load_w3i, save_w3i

        _app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(prefix="w3meta_dlg_") as td:
            proj = Path(td)
            map_dir = proj / "dist" / "maps" / "demo"
            save_w3i(map_dir / "map" / "war3map.w3i", create_blank_w3i("旧图名", 64, 64))
            cfg = StudioConfig(project_dir=str(proj), tools_dir=str(STUDIO_ROOT.parent), map_name="demo")
            logs: list[str] = []
            dlg = MapPropertiesDialog(cfg, on_log=lambda l, m: logs.append(f"[{l}] {m}"))
            dlg.ed_real_name.setText("新属性测试图")
            dlg.ed_author.setText("属性作者")
            with patch("war3py_studio.qt_ui.map_properties_dialog.save_config"):
                dlg._on_save()
            dlg.close()

            self.assertTrue((proj / "project.toml").is_file())
            w3i = load_w3i(map_dir / "map" / "war3map.w3i")
            self.assertEqual(w3i.map_name, "新属性测试图")
            self.assertEqual(w3i.author, "属性作者")

    def test_all_themes_qss_and_log_contrast(self) -> None:
        from PySide6.QtGui import QColor
        from war3py_studio.qt_ui.theme import QT_THEMES, build_qss, get_log_colors

        for key, theme in QT_THEMES.items():
            qss = build_qss(key)
            for selector in ("QMenu {", "QMenu::item {", "QToolTip {", "QMessageBox", "QGroupBox {", "QComboBox QAbstractItemView"):
                self.assertIn(selector, qss, f"Missing {selector} in theme {key}")
            cols = get_log_colors(key)
            is_dark = theme["is_dark"] == "1"
            for lv in ("OK", "INFO", "WARN", "ERROR", "CMD", "stdout"):
                lum = QColor(cols[lv]).lightness()
                if is_dark:
                    self.assertGreater(lum, 130, f"Dark theme {key} {lv} too dim: {cols[lv]}")
                else:
                    self.assertLess(lum, 130, f"Light theme {key} {lv} too bright on white: {cols[lv]}")

    def test_release_tier1_ast_strip_and_mpq_encryption(self) -> None:
        import struct
        import subprocess
        from war3py_studio.runner import _strip_python_source_for_release
        from war3py_studio.w3i_binary import create_blank_w3i, save_w3i

        # 1. 验证 AST 注释/docstring 剥离与运行时零副作用
        sample_src = '''"""模块级内部注释，不应出现在发布包中"""
# 顶部普通注释
MAGIC_TEXT = "保留的业务字符串"

class EmptyDocClass:
    """仅含 docstring 的空类"""

class HeroCalc:
    """英雄数值公式说明"""
    def calc(self, base: int) -> int:
        """内部伤害公式注释"""
        # 行内注释
        assert base >= 0
        return base * 2 + 10

    async def empty_async(self):
        """仅含 docstring 的异步函数"""
'''
        stripped = _strip_python_source_for_release(sample_src)
        self.assertNotIn("模块级内部注释", stripped)
        self.assertNotIn("顶部普通注释", stripped)
        self.assertNotIn("英雄数值公式说明", stripped)
        self.assertNotIn("内部伤害公式注释", stripped)
        self.assertNotIn("行内注释", stripped)
        self.assertIn("保留的业务字符串", stripped)
        self.assertIn("assert base >= 0", stripped)

        ns: dict = {}
        exec(compile(stripped, "<release_test>", "exec"), ns)
        self.assertEqual(ns["MAGIC_TEXT"], "保留的业务字符串")
        self.assertEqual(ns["HeroCalc"]().calc(15), 40)
        self.assertIsNotNone(ns["EmptyDocClass"]())

        # 2. 验证 w3pack --mode release 写入 MPQ_FILE_ENCRYPTED|MPQ_FILE_FIX_KEY 且可正确往返
        w3pack_exe = STUDIO_ROOT.parent / "w3pack" / "w3pack.exe"
        if not w3pack_exe.is_file():
            self.skipTest("w3pack.exe not available")

        with tempfile.TemporaryDirectory(prefix="w3enc_test_") as td:
            root = Path(td)
            mdir = root / "map_src"
            save_w3i(mdir / "map" / "war3map.w3i", create_blank_w3i("加密测试图", 64, 64))
            (mdir / "map" / "war3map.j").write_text("function main takes nothing returns nothing\nendfunction\n", encoding="utf-8")

            out_rel = root / "rel.w3x"
            subprocess.run(
                [str(w3pack_exe), "pack", str(mdir), str(out_rel), "--mode", "release"],
                check=True,
                stdout=subprocess.DEVNULL,
            )
            raw = out_rel.read_bytes()
            # 确认发布包不含明文 war3map.j 内容（已压缩并加密）
            self.assertNotIn(b"function main takes nothing", raw)
            # 确认 MPQ 头存在
            mpq_off = raw.find(b"MPQ\x1a")
            self.assertGreaterEqual(mpq_off, 512)
            # 确认 w3pack unpack 可以正确解密并还原 war3map.j
            verify = root / "verify"
            subprocess.run([str(w3pack_exe), "unpack", str(out_rel), str(verify)], check=True, stdout=subprocess.DEVNULL)
            self.assertEqual(
                (verify / "map" / "war3map.j").read_text(encoding="utf-8"),
                "function main takes nothing returns nothing\nendfunction\n",
            )

    def test_release_private_obfuscation_plugin(self) -> None:
        from war3py_studio.obfuscation_plugin import load_release_obfuscation_plugin
        from war3py_studio.runner import _stage_release_scripts

        with tempfile.TemporaryDirectory(prefix="w3obf_plugin_") as td:
            proj = Path(td)
            src = proj / "src"
            src.mkdir(parents=True)
            (src / "good.py").write_text('"""doc"""\nVAL = 1\n', encoding="utf-8")
            (src / "bad_trigger.py").write_text("OK = 42\n", encoding="utf-8")
            (src / "cfg.json").write_text('{"k": 1}\n', encoding="utf-8")

            # 写入项目私有混淆插件（不会打进 staging）
            (proj / "obfuscate_plugin.py").write_text(
                '''from pathlib import Path

def transform_python(rel_path: str, source: str, ctx: dict) -> str:
    if rel_path == "bad_trigger.py":
        return "def broken(:"  # 故意返回非法语法，测试安全回退
    return source + f"PLUGIN_SEED = {ctx['seed']!r}\\n"

def transform_json(rel_path: str, text: str, ctx: dict) -> str:
    return text.replace('"k":1', f'"k":1,"s":"{ctx["seed"]}"')

def transform_jass(jass_text: str, ctx: dict) -> str:
    return "\\n".join(ln for ln in jass_text.splitlines() if not ln.strip().startswith("//"))

def on_post_stage(stage_dir: Path, ctx: dict) -> None:
    (stage_dir / "_injected_decoder.py").write_text(f"SEED = {ctx['seed']!r}\\n", encoding="utf-8")
''',
                encoding="utf-8",
            )
            (proj / "project.toml").write_text(
                '[release.obfuscation]\nseed = "MAP_A_SECRET_99"\n',
                encoding="utf-8",
            )

            logs: list[str] = []
            on_log = lambda lv, msg: logs.append(f"[{lv}] {msg}")
            plugin = load_release_obfuscation_plugin(proj, map_name="demo", version="1.0.0", on_log=on_log)
            self.assertIsNotNone(plugin)
            assert plugin is not None
            self.assertEqual(plugin.ctx["seed"], "MAP_A_SECRET_99")

            stage = proj / "_stage"
            _stage_release_scripts(proj, src, stage, on_log=on_log, obf_plugin=plugin)

            # 1. good.py 被插件成功变换且不含原 docstring
            good_out = (stage / "good.py").read_text(encoding="utf-8")
            self.assertIn("PLUGIN_SEED = 'MAP_A_SECRET_99'", good_out)
            self.assertNotIn("doc", good_out)
            # 2. bad_trigger.py 因插件返回非法语法自动安全回退
            self.assertEqual((stage / "bad_trigger.py").read_text(encoding="utf-8").strip(), "OK = 42")
            self.assertEqual(plugin.py_fallback, 1)
            # 3. json 与 on_post_stage 钩子生效
            self.assertIn('"s":"MAP_A_SECRET_99"', (stage / "cfg.json").read_text(encoding="utf-8"))
            self.assertTrue((stage / "_injected_decoder.py").is_file())
            # 4. transform_jass 生效
            self.assertEqual(plugin.transform_jass("// 注释\nfunction main takes nothing returns nothing\nendfunction"), "function main takes nothing returns nothing\nendfunction")
            # 5. 插件本体绝不会被打包进 staging（即便 legacy 根目录模式）
            stage_legacy = proj / "_stage_legacy"
            _stage_release_scripts(proj, proj, stage_legacy, on_log=on_log, obf_plugin=plugin)
            self.assertFalse((stage_legacy / "obfuscate_plugin.py").exists())


class TestMapResize(unittest.TestCase):
    def test_resize_expand_and_crop_preserves_world_coords_and_syncs_files(self) -> None:
        from war3py_studio.blank_map import generate_blank_python_map
        from war3py_studio.map_resize import read_map_size_info, resize_map_lni
        from war3py_studio.terrain_editor.store import load_w3e, save_w3e
        from war3py_studio.w3i_binary import load_w3i

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "proj"
            proj.mkdir()
            lni = proj / "dist" / "maps" / "demo"
            runtime_assets = root / "empty_runtime"
            runtime_assets.mkdir()

            generate_blank_python_map(lni, "DemoResize", proj, runtime_assets, width=64, height=64)

            # 在旧图 (32, 32)（世界坐标 0,0）写入特征高度/贴图、WPM 覆盖位与 SHD 阴影
            w3e_path = lni / "map" / "war3map.w3e"
            w3e = load_w3e(w3e_path)
            orig_world = w3e.grid_to_world(32, 32)
            self.assertEqual(orig_world, (0.0, 0.0))
            i0 = w3e.idx(32, 32)
            w3e.ground_heights[i0] = 0x2456
            w3e.set_tex(32, 32, 2)
            w3e.set_wpm_override(128, 128, 0x0E)
            save_w3e(w3e_path, w3e, also_update_wpm=True)

            shd_path = lni / "map" / "war3map.shd"
            shd = bytearray(shd_path.read_bytes())
            shd[128 * (64 * 4) + 128] = 0xFF
            shd_path.write_bytes(bytes(shd))

            # 1. 居中对称扩充 64x64 -> 128x128（四边各 +32）
            info, msg = resize_map_lni(lni, add_left=32, add_right=32, add_bottom=32, add_top=32, regenerate_minimap=False)
            self.assertEqual((info.width, info.height), (128, 128))
            self.assertEqual((info.playable_width, info.playable_height), (116, 116))
            self.assertIn("64×64 -> 128×128", msg)

            w3e2 = load_w3e(w3e_path)
            self.assertEqual((w3e2.grid_w, w3e2.grid_h), (129, 129))
            self.assertEqual(w3e2.grid_to_world(64, 64), (0.0, 0.0))
            self.assertEqual(w3e2.ground_heights[w3e2.idx(64, 64)], 0x2456)
            self.assertEqual(w3e2.get_tex(64, 64), 2)

            # WPM 覆盖位同步平移 (+128, +128) -> (256, 256)
            grid2 = w3e2.build_wpm_grid(apply_override=True)
            self.assertEqual(grid2[256 * w3e2.wpm_w + 256], 0x0E)

            # SHD 阴影同步平移到 (256, 256)
            shd2 = shd_path.read_bytes()
            self.assertEqual(len(shd2), 512 * 512)
            self.assertEqual(shd2[256 * 512 + 256], 0xFF)

            # W3I 与 war3map.j / w3i.ini 同步
            w3i2 = load_w3i(lni / "map" / "war3map.w3i")
            self.assertEqual((w3i2.playable_width, w3i2.playable_height), (116, 116))
            j_txt = (lni / "map" / "war3map.j").read_text(encoding="utf-8")
            self.assertIn("call SetCameraBounds(-7424.0, -7680.0, 7424.0, 7168.0", j_txt)
            ini_txt = (lni / "table" / "w3i.ini").read_text(encoding="utf-8")
            self.assertIn("地图宽度 = 128", ini_txt)
            self.assertIn("地图长度 = 128", ini_txt)

            # 2. 非对称裁剪回 96x64（西 -32，北 -64），原世界 (0,0) 移动到 (32, 64) 仍保持世界坐标 (0,0)
            info3, _ = resize_map_lni(lni, add_left=-32, add_right=0, add_bottom=0, add_top=-64, regenerate_minimap=False)
            self.assertEqual((info3.width, info3.height), (96, 64))
            w3e3 = load_w3e(w3e_path)
            self.assertEqual(w3e3.grid_to_world(32, 64), (0.0, 0.0))
            self.assertEqual(w3e3.ground_heights[w3e3.idx(32, 64)], 0x2456)
            self.assertEqual(read_map_size_info(lni).width, 96)  # type: ignore[union-attr]

            # 3. 非法尺寸校验（非 32 倍数）
            with self.assertRaises(ValueError):
                resize_map_lni(lni, add_right=10, regenerate_minimap=False)


class TestTerrainClipboard(unittest.TestCase):
    def test_magic_wand_rect_copy_transform_and_paste(self) -> None:
        from war3py_studio.terrain_editor.store import PlacedUnit, W3eMap
        from war3py_studio.terrain_editor.terrain_clipboard import (
            copy_terrain_patch,
            magic_wand_select_vertices,
            paste_terrain_patch,
            polygon_select_vertices,
            rect_select_vertices,
            transform_terrain_patch,
        )

        gw, gh = 17, 17
        total = gw * gh
        w3e = W3eMap(
            version=11,
            tileset=b"L",
            custom_tileset=0,
            ground_tiles=["Ldrt", "Lgrs", "Lrok"],
            cliff_tiles=["CLdi"],
            grid_w=gw,
            grid_h=gh,
            center_x=-1024.0,
            center_y=-1024.0,
            ground_heights=[0x2000] * total,
            water_raws=[0x2000] * total,
            flags_and_texs=[0] * total,
            details=[0] * total,
            cliff_and_layers=[0xF2] * total,
        )

        # 在 [2..4, 2..3] 刷出一块 3x2 的岩石高台（tex=2, layer=4, height=0x2300）
        for gy in (2, 3):
            for gx in (2, 3, 4):
                i = w3e.idx(gx, gy)
                w3e.set_tex(gx, gy, 2)
                w3e.set_layer(gx, gy, 4)
                w3e.ground_heights[i] = 0x2300
        # 在 (3, 2) 放一个特征最高点 + WPM 阻挡 + 单位
        w3e.ground_heights[w3e.idx(4, 3)] = 0x2555
        w3e.set_wpm_override(8, 8, 0x0E)
        ux, uy = w3e.grid_to_world(4.0, 3.0)
        units = [PlacedUnit(type_id="hfoo", x=ux, y=uy, z=0.0, angle_deg=90.0, scale=1.0, player=0, creation_id=1)]

        # 1. 魔棒选取（tex_and_layer）应精确选中这 6 个点
        wand = magic_wand_select_vertices(w3e, 2, 2, mode="tex_and_layer")
        self.assertEqual(len(wand), 6)
        self.assertIn((4, 3), wand)
        self.assertNotIn((1, 2), wand)

        # 2. 矩形框选 + 复制（含单位）
        rect = rect_select_vertices(w3e, 2, 2, 4, 3)
        self.assertEqual(rect, wand)
        patch = copy_terrain_patch(w3e, rect, units=units, include_units=True)
        self.assertIsNotNone(patch)
        assert patch is not None
        self.assertEqual((patch.width, patch.height), (3, 2))
        self.assertEqual(len(patch.units), 1)

        # 3. 顺时针旋转 90° -> 尺寸变为 2x3，粘贴到中心 (11, 11)
        rot_patch = transform_terrain_patch(patch, rotate_cw_steps=1)
        self.assertEqual((rot_patch.width, rot_patch.height), (2, 3))
        mod_v, mod_u, _ = paste_terrain_patch(
            w3e,
            rot_patch,
            11.0,
            11.0,
            units_dst=units,
            paste_units=True,
        )
        self.assertEqual(mod_v, 6)
        self.assertEqual(mod_u, 1)
        self.assertEqual(len(units), 2)
        self.assertAlmostEqual(units[1].angle_deg, 0.0, places=3)  # 90° 顺时针转 90° -> 0°

        # 旋转后原 (dx=2, dy=1) -> (nx=1, ny=0)，粘贴基点 base_gx=10, base_gy=10 -> (11, 10)
        self.assertEqual(w3e.ground_heights[w3e.idx(11, 10)], 0x2555)
        self.assertEqual(w3e.get_tex(11, 10), 2)
        self.assertEqual(w3e.get_layer(11, 10), 4)

        # 4. 仅粘贴地表纹理（不覆盖高度）
        w3e.ground_heights[w3e.idx(14, 14)] = 0x1999
        paste_terrain_patch(
            w3e,
            patch,
            14.0,
            14.0,
            paste_height=False,
            paste_cliff=False,
            paste_tex=True,
            paste_water=False,
            paste_flags=False,
            paste_wpm=False,
        )
        self.assertEqual(w3e.ground_heights[w3e.idx(14, 14)], 0x1999)
        self.assertEqual(w3e.get_tex(14, 14), 2)

        # 5. 钢笔 / 自由套索凹多边形闭合选区（L 形）
        l_poly = [(2.0, 2.0), (6.0, 2.0), (6.0, 4.0), (4.0, 4.0), (4.0, 6.0), (2.0, 6.0)]
        poly_sel = polygon_select_vertices(w3e, l_poly)
        self.assertIn((3, 3), poly_sel)
        self.assertIn((3, 5), poly_sel)
        self.assertIn((5, 3), poly_sel)
        self.assertNotIn((5, 5), poly_sel)  # 凹口外部不应被选中
        self.assertNotIn((1, 1), poly_sel)


class TestCodeStructureManager(unittest.TestCase):
    def test_scan_layers_ast_symbols_cross_refs_and_scaffold(self) -> None:
        from war3py_studio.code_structure import create_module_from_template, scan_project_structure

        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "demo_proj"
            (proj / "src" / "trigger" / "玩法").mkdir(parents=True)
            (proj / "src" / "gameplay").mkdir(parents=True)
            (proj / "src" / "game_ui").mkdir(parents=True)
            (proj / "src" / "data").mkdir(parents=True)
            (proj / "src" / "tools").mkdir(parents=True)
            (proj / "tables").mkdir(parents=True)
            (proj / "design").mkdir(parents=True)
            (proj / "core").mkdir(parents=True)
            lni = proj / "dist" / "maps" / "demo"
            (lni / "objects").mkdir(parents=True)
            (lni / "objects" / "unit.json").write_text(
                '{"h001": {"_parent": "hfoo", "Name": "圣光守卫"}}\n',
                encoding="utf-8",
            )

            # 业务脚本：引用存在的自定义物编 h001、悬空自定义物编 A999、悬空区域 Region_007，以及非物编短词不应误报
            (proj / "src" / "gameplay" / "wave.py").write_text(
                '"""gameplay/wave.py — 波次刷怪管理器（注：h888 在注释中不应误报）。"""\n\n'
                "from src.gameplay.heroes import h16_knight\n\n"
                "class WaveManager:\n"
                '    """控制刷怪波次。"""\n\n'
                '    HERO_ID = "h001"\n'
                '    BAD_SKILL = "A999"\n'
                '    SPAWN_RCT = "Region_007"\n'
                '    NORMAL_WORD = "name"\n'
                '    UI_KEY = "btn2"\n'
                '    VER_TAG = "v100"\n\n'
                "    def start(self, wave: int) -> None:\n"
                "        pass\n",
                encoding="utf-8",
            )
            # 带语法错误的触发器脚本
            (proj / "src" / "trigger" / "玩法" / "broken.py").write_text("def oops(:\n    pass\n", encoding="utf-8")
            (proj / "core" / "unit.py").write_text('"""底层单位封装。"""\nclass Unit:\n    pass\n', encoding="utf-8")
            (proj / "src" / "async_engine.py").write_text('"""异步引擎。"""\n', encoding="utf-8")
            (proj / "src" / "tools" / "win32_input.py").write_text('"""tools/win32_input.py - 输入封装"""\n', encoding="utf-8")
            (proj / "src" / "game_ui" / "hud.py").write_text('"""主界面 HUD。"""\n', encoding="utf-8")
            (proj / "src" / "data" / "items.py").write_text('"""装备数据定义。"""\n', encoding="utf-8")
            (proj / "tables" / "cfg.csv").write_text("id,name\n1,a\n", encoding="utf-8")
            (proj / "README.md").write_text("# 根目录说明\n", encoding="utf-8")
            (proj / "design" / "README.md").write_text(
                "# 策划总览\n\n## 核心玩法\n\n```python\n# 代码块里的注释不应被提取成标题\n```\n",
                encoding="utf-8",
            )
            (proj / ".war3py_object_favorites.json").write_text("{}\n", encoding="utf-8")

            # 脚手架新建模块
            created = create_module_from_template(proj, "hero", "h16_knight", "圣骑士英雄")
            self.assertTrue(created.is_file())
            self.assertEqual(created.name, "h16_knight.py")

            rep = scan_project_structure(proj, lni_dir=lni, tools_dir=None)
            self.assertEqual(rep.syntax_error_count, 1)
            by_rel = {f.rel_path: f for f in rep.files}
            self.assertEqual(by_rel["src/gameplay/wave.py"].layer, "gameplay")
            self.assertEqual(by_rel["core/unit.py"].layer, "framework")
            self.assertEqual(by_rel["src/async_engine.py"].layer, "framework")
            self.assertEqual(by_rel["src/tools/win32_input.py"].layer, "framework")
            self.assertEqual(by_rel["src/game_ui/hud.py"].layer, "game_ui")
            self.assertEqual(by_rel["src/data/items.py"].layer, "data")
            self.assertEqual(by_rel["tables/cfg.csv"].layer, "data")
            self.assertEqual(by_rel["README.md"].layer, "other")
            self.assertEqual(by_rel["design/README.md"].layer, "design")
            md_headings = [(s.name, s.signature) for s in by_rel["design/README.md"].symbols]
            self.assertEqual(md_headings, [("策划总览", "H1"), ("核心玩法", "H2")])
            self.assertNotIn(".war3py_object_favorites.json", by_rel)
            self.assertTrue(by_rel["src/gameplay/wave.py"].summary.startswith("波次刷怪管理器"))
            self.assertEqual(by_rel["src/tools/win32_input.py"].summary, "输入封装")
            self.assertEqual(by_rel["src/gameplay/heroes/h16_knight.py"].layer, "gameplay")

            # AST 符号提取校验
            wave_syms = [(s.name, s.kind) for s in by_rel["src/gameplay/wave.py"].symbols]
            self.assertIn(("WaveManager", "class"), wave_syms)
            self.assertIn(("start", "method"), wave_syms)

            # 代码↔物编/区域双向引用校验
            refs_by_id = {r.ref_id: r for r in by_rel["src/gameplay/wave.py"].refs}
            self.assertIn("h001", refs_by_id)
            self.assertEqual(refs_by_id["h001"].status, "custom")
            self.assertEqual(refs_by_id["h001"].display_name, "圣光守卫")
            self.assertIn("A999", refs_by_id)
            self.assertEqual(refs_by_id["A999"].status, "missing")
            self.assertIn("Region_007", refs_by_id)
            self.assertEqual(refs_by_id["Region_007"].status, "missing")
            self.assertNotIn("name", refs_by_id)
            self.assertNotIn("btn2", refs_by_id)
            self.assertNotIn("v100", refs_by_id)
            self.assertNotIn("h888", refs_by_id)  # docstring 里的 ID 不应误报

            # 模块双向依赖校验
            self.assertIn("src/gameplay/heroes/h16_knight.py", by_rel["src/gameplay/wave.py"].internal_deps)
            self.assertIn("src/gameplay/wave.py", by_rel["src/gameplay/heroes/h16_knight.py"].imported_by)

            # 忽略列表持久化校验
            from war3py_studio.code_structure import save_ignored_ref_ids

            save_ignored_ref_ids(proj, {"A999"})
            rep2 = scan_project_structure(proj, lni_dir=lni, tools_dir=None)
            self.assertNotIn("A999", {r.ref_id for r in rep2.refs})


class TestObjectPageExternalSync(unittest.TestCase):
    def test_external_reload_conflict_guard_and_no_stale_overwrite(self) -> None:
        import json
        import os
        import time
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.object_editor.store import ObjectEntry, load_map_objects, save_map_objects
        from war3py_studio.qt_ui.object_page import QtObjectEditorPage

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(prefix="w3obj_watch_") as td:
            proj = Path(td)
            lni_dir = proj / "dist" / "maps" / "demo"
            (lni_dir / "objects").mkdir(parents=True)

            save_map_objects(
                lni_dir,
                "unit",
                [ObjectEntry(obj_id="h001", fields={"_parent": '"hfoo"', "Name": '"旧BOSS"'})],
            )
            cfg = StudioConfig(project_dir=str(proj), tools_dir=str(STUDIO_ROOT.parent), map_name="demo")
            logs: list[str] = []
            page = QtObjectEditorPage(lambda: cfg, lambda lvl, msg: logs.append(f"[{lvl}] {msg}"))
            page.reload(force=True)
            self.assertEqual([e.obj_id for e in page._entries["unit"]], ["h001"])

            # 1. 本地无未保存修改时，外部写入 unit.json 与 .war3py_object_folders.json -> 自动热重载
            new_units = [
                ObjectEntry(obj_id="h001", fields={"_parent": '"hfoo"', "Name": '"旧BOSS"'}),
                ObjectEntry(obj_id="H002", fields={"_parent": '"Hpal"', "Name": '"新英雄"'}),
                ObjectEntry(obj_id="h003", fields={"_parent": '"hfoo"', "Name": '"进攻小怪"'}),
            ]
            save_map_objects(lni_dir, "unit", new_units)
            folders_path = proj / ".war3py_object_folders.json"
            folders_path.write_text(
                json.dumps(
                    {"demo": {"unit": {"folders": ["英雄", "进攻怪物"], "assign": {"H002": "英雄", "h003": "进攻怪物"}}}},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            self.assertTrue(page._check_external_changes())
            self.assertEqual([e.obj_id for e in page._entries["unit"]], ["h001", "H002", "h003"])
            folders, assign = page._cat_folder_data()
            self.assertEqual(folders, ["英雄", "进攻怪物"])
            self.assertEqual(assign.get("H002"), "英雄")
            # 再次检测应无变更
            self.assertFalse(page._check_external_changes())

            # 2. 本地无未保存修改时，外部刚写入磁盘但尚未触发定时检测，此时按 Ctrl+S (save_all) 不得用旧缓存反向覆盖磁盘
            save_map_objects(
                lni_dir,
                "unit",
                new_units + [ObjectEntry(obj_id="h004", fields={"_parent": '"hfoo"', "Name": '"外部新增BOSS"'})],
            )
            # 强制推进 mtime 避免极快写入同时间戳
            ujson = lni_dir / "objects" / "unit.json"
            st = ujson.stat()
            os.utime(ujson, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
            res = page.save_all()
            self.assertFalse(res)
            disk_ids = [e.obj_id for e in load_map_objects(lni_dir, "unit")]
            self.assertIn("h004", disk_ids)
            self.assertIn("h004", [e.obj_id for e in page._entries["unit"]])

            # 3. 本地存在未保存修改时，外部修改磁盘 -> 不丢弃本地修改，显示冲突提示条
            page._entries["unit"][0].fields["Name"] = '"本地未保存修改"'
            page._mark_dirty()
            save_map_objects(
                lni_dir,
                "unit",
                new_units + [
                    ObjectEntry(obj_id="h004", fields={"_parent": '"hfoo"', "Name": '"外部新增BOSS"'}),
                    ObjectEntry(obj_id="h005", fields={"_parent": '"hfoo"', "Name": '"外部第五单位"'}),
                ],
            )
            st2 = ujson.stat()
            os.utime(ujson, ns=(st2.st_atime_ns, st2.st_mtime_ns + 20_000_000))
            self.assertTrue(page._check_external_changes())
            self.assertTrue(page._external_conflict)
            self.assertFalse(page.ext_change_bar.isHidden())
            self.assertEqual(page._entries["unit"][0].fields["Name"], '"本地未保存修改"')

            # 4. 点击「重新加载磁盘版本」后，冲突清除并加载最新磁盘数据
            page._on_accept_external_reload()
            self.assertFalse(page._external_conflict)
            self.assertTrue(page.ext_change_bar.isHidden())
            self.assertIn("h005", [e.obj_id for e in page._entries["unit"]])

            page._ext_poll_timer.stop()
            page.close()
            app.processEvents()


class TestTerrainPageExternalResizeSync(unittest.TestCase):
    def test_external_map_resize_auto_reloads_terrain_page(self) -> None:
        import os
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.map_resize import resize_map_lni
        from war3py_studio.qt_ui.terrain_page import QtTerrainEditorPage
        from war3py_studio.terrain_editor.store import W3eMap, load_w3e, save_w3e
        from war3py_studio.w3i_binary import create_blank_w3i, save_w3i

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(prefix="w3terr_resize_") as td:
            proj = Path(td)
            lni_dir = proj / "dist" / "maps" / "demo"
            map_dir = lni_dir / "map"
            map_dir.mkdir(parents=True)

            gw, gh = 65, 65
            total = gw * gh
            w3e = W3eMap(
                version=11,
                tileset=b"L",
                custom_tileset=1,
                ground_tiles=["Ldrt", "Lgrs"],
                cliff_tiles=["CLdi", "CDsq"],
                grid_w=gw,
                grid_h=gh,
                center_x=-4096.0,
                center_y=-4096.0,
                ground_heights=[8192] * total,
                water_raws=[0x2000] * total,
                flags_and_texs=[0] * total,
                details=[0] * total,
                cliff_and_layers=[2] * total,
            )
            save_w3e(map_dir / "war3map.w3e", w3e, also_update_wpm=True)
            save_w3i(map_dir / "war3map.w3i", create_blank_w3i("地形尺寸刷新测试", 64, 64))

            cfg = StudioConfig(project_dir=str(proj), tools_dir=str(STUDIO_ROOT.parent), map_name="demo")
            page = QtTerrainEditorPage(lambda: cfg, lambda _lvl, _msg: None)
            page.reload(force=True)
            self.assertIsNotNone(page._w3e)
            self.assertEqual((page._w3e.grid_w, page._w3e.grid_h), (65, 65))

            # 1. 外部将地图从 64x64 拓展为 96x96 -> 地形页自动检测并热重载到 97x97
            resize_map_lni(lni_dir, add_left=0, add_right=32, add_bottom=0, add_top=32, regenerate_minimap=False)
            w3e_p = map_dir / "war3map.w3e"
            st = w3e_p.stat()
            os.utime(w3e_p, ns=(st.st_atime_ns, st.st_mtime_ns + 10_000_000))
            self.assertTrue(page._check_external_changes())
            self.assertEqual((page._w3e.grid_w, page._w3e.grid_h), (97, 97))
            self.assertIsNotNone(page.gl_view._Z_grid)
            self.assertEqual(page.gl_view._Z_grid.shape, (97, 97))

            # 2. 本地无修改时外部再次拓展到 128x128，若先按 save_all 也不得用旧 96x96 覆盖磁盘
            resize_map_lni(lni_dir, add_left=32, add_right=0, add_bottom=32, add_top=0, regenerate_minimap=False)
            st2 = w3e_p.stat()
            os.utime(w3e_p, ns=(st2.st_atime_ns, st2.st_mtime_ns + 20_000_000))
            self.assertFalse(page.save_all(silent=False))
            self.assertEqual((page._w3e.grid_w, page._w3e.grid_h), (129, 129))
            reloaded_disk = load_w3e(w3e_p)
            self.assertEqual((reloaded_disk.grid_w, reloaded_disk.grid_h), (129, 129))

            # 3. 标清与高清 (2x/4x) 地表图集维度分类校验（恒定 4 行，2:1 为 8x4，1:1 为 4x4）
            cls = page.gl_view._classify_terrain_atlas
            self.assertEqual(cls(512, 256), (True, 8, 4))
            self.assertEqual(cls(256, 256), (True, 4, 4))
            self.assertEqual(cls(1024, 512), (True, 8, 4))
            self.assertEqual(cls(512, 512), (True, 4, 4))
            self.assertEqual(cls(2048, 1024), (True, 8, 4))

            # 4. 空白地图与地图扩充/画笔均自动分配非全零的地表变体(0~15)与悬崖变体(0~2)
            from war3py_studio.blank_map import _build_w3e

            raw_blank = _build_w3e(32, 32)
            bw3e_p = proj / "blank_var.w3e"
            bw3e_p.write_bytes(raw_blank)
            bw3e = load_w3e(bw3e_p)
            g_vars = {d & 0x1F for d in bw3e.details}
            c_vars = {(d >> 5) & 0x07 for d in bw3e.details}
            self.assertGreater(len(g_vars), 8)
            self.assertEqual(c_vars, {0, 1, 2})
            # 扩充区域同样具有随机地表与悬崖变体
            ext_g_vars = {reloaded_disk.details[reloaded_disk.idx(x, 0)] & 0x1F for x in range(32)}
            ext_c_vars = {(reloaded_disk.details[reloaded_disk.idx(x, 0)] >> 5) & 0x07 for x in range(32)}
            self.assertGreater(len(ext_g_vars), 4)
            self.assertGreater(len(ext_c_vars), 1)

            # 5. 大量装饰物(600个)空间分块静态合批、向量化坐标与场景大纲限量防卡顿
            from war3py_studio.terrain_editor.store import PlacedDoodad

            bulk_d = [
                PlacedDoodad(
                    type_id="LTlt",
                    variation=i % 3,
                    x=-2000.0 + (i % 30) * 128.0,
                    y=-2000.0 + (i // 30) * 128.0,
                    z=0.0,
                    angle_deg=float((i * 37) % 360),
                    scale_x=1.0,
                    scale_y=1.0,
                    scale_z=1.0,
                    creation_id=i + 1,
                )
                for i in range(600)
            ]
            page._doodads = bulk_d
            page.gl_view.set_doodads(bulk_d, {})
            page.gl_view._ensure_doodad_batches()
            self.assertGreaterEqual(len(page.gl_view._doodad_chunks), 2)
            self.assertEqual(len(page.gl_view._ensure_doodad_xyz()), 600)
            page._refresh_unit_tree()
            self.assertLessEqual(page.unit_tree.topLevelItemCount(), 305)
            self.assertIn("600饰", page.lbl_unit_cnt.text())

            # 5. 外部修改 war3mapUnits.doo（摆放/移动单位）触发轻量热重载且不重置当前镜头位置
            from war3py_studio.terrain_editor.store import PlacedUnit, save_units_doo

            page.gl_view.cam.target_x = 1234.0
            page.gl_view.cam.target_y = -2345.0
            units_p = map_dir / "war3mapUnits.doo"
            save_units_doo(
                units_p,
                [PlacedUnit(type_id="hfoo", x=1200.0, y=-2300.0, z=0.0, angle_deg=270.0, player=0, creation_id=1)],
            )
            self.assertTrue(page._check_external_changes())
            self.assertEqual(len(page._units), 1)
            self.assertEqual(page._units[0].type_id, "hfoo")
            self.assertEqual(len(page.gl_view._units), 1)
            self.assertAlmostEqual(page.gl_view.cam.target_x, 1234.0, places=1)
            self.assertAlmostEqual(page.gl_view.cam.target_y, -2345.0, places=1)

            # 6. 物编 objects/unit.json 与 .war3py_object_folders.json 更新后，地形页无损即时同步单位目录、收纳分组与 3D 元数据
            import json
            from war3py_studio.object_editor.store import ObjectEntry, save_map_objects

            save_map_objects(
                lni_dir,
                "unit",
                [ObjectEntry(obj_id="h001", fields={"_parent": '"hfoo"', "Name": '"实时同步测试兵"', "modelScale": "1.8"})],
            )
            (proj / ".war3py_object_folders.json").write_text(
                json.dumps({"demo": {"unit": {"folders": ["英雄", "进攻怪物"], "assign": {"h001": "进攻怪物"}}}}, ensure_ascii=False),
                encoding="utf-8",
            )
            page._set_tool("place_unit")
            self.assertTrue(page._check_external_changes())
            self.assertEqual(page._unit_name_map.get("h001"), "实时同步测试兵")
            self.assertEqual(page.gl_view._unit_name_map.get("h001"), "实时同步测试兵")
            self.assertEqual(page.gl_view._unit_meta_map.get("h001", {}).get("model_scale"), "1.8")
            top_labels = [page._ucat_tree.topLevelItem(i).text(0) for i in range(page._ucat_tree.topLevelItemCount())]
            self.assertTrue(any("进攻怪物 (1)" in t for t in top_labels), f"Expected folder in {top_labels}")

            page._ext_poll_timer.stop()
            page.close()
            app.processEvents()


class TestUIDesignerAndLiveBridge(unittest.TestCase):
    def test_schema_anchors_compiler_and_qt_designer_page(self) -> None:
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.ui_designer_page import QtUIDesignerPage
        from war3py_studio.ui_designer.schema import (
            ANCHOR_PRESETS,
            BUILTIN_TEMPLATES,
            abs_to_anchored,
            compile_layout_to_imgui_windows,
            create_template_doc,
            load_layout_file,
            resolve_abs_rect,
            save_layout_file,
        )

        # 1. 9 锚点正反算无损校验
        for anc in ANCHOR_PRESETS:
            rx, ry = abs_to_anchored(420.0, 260.0, 300.0, 120.0, anc, 1920.0, 1080.0)
            ax, ay, aw, ah = resolve_abs_rect(rx, ry, 300.0, 120.0, anc, 1920.0, 1080.0)
            self.assertAlmostEqual(ax, 420.0, places=1)
            self.assertAlmostEqual(ay, 260.0, places=1)
            self.assertEqual((aw, ah), (300.0, 120.0))

        # 2. 全部内置模板生成、持久化与 ImGui 编译（free + flow + {{key}} + bind_key）
        with tempfile.TemporaryDirectory(prefix="w3ui_designer_") as td:
            proj = Path(td)
            layouts_dir = proj / "src" / "ui_layouts"
            for tpl_key in BUILTIN_TEMPLATES:
                doc = create_template_doc(tpl_key, f"test_{tpl_key}")
                out_p = layouts_dir / f"test_{tpl_key}.ui.json"
                save_layout_file(out_p, doc)
                reloaded = load_layout_file(out_p)
                self.assertEqual(reloaded["id"], f"test_{tpl_key}")
                wins = compile_layout_to_imgui_windows(reloaded, {"wave": 7, "base_hp_ratio": 0.42})
                self.assertGreater(len(wins), 0)

            hud_doc = create_template_doc("hud_top_bar", "hud_live")
            wins_free = compile_layout_to_imgui_windows(hud_doc, {"wave": 9, "alive": 12, "base_hp_ratio": 0.6})
            # free 模式：单 ImGui 窗口内绝对坐标定位（pos: [x, y]），不再拆成多个微窗口
            self.assertEqual(len(wins_free), 1)
            self.assertEqual(len(wins_free[0][1]["widgets"]), 2)
            stat_w = wins_free[0][1]["widgets"][0]
            self.assertEqual(stat_w["pos"], [14.0, 10.0])
            self.assertIn("第 9 / 15 波", stat_w["left"])
            self.assertIn("12", stat_w["right"])
            prog_w = wins_free[0][1]["widgets"][1]
            self.assertEqual(prog_w["pos"], [14.0, 40.0])
            self.assertAlmostEqual(prog_w["value"], 0.6, places=2)

            # flow 模式：合并为单个 ImGui 窗口
            hud_doc["widgets"][0]["props"]["layout_mode"] = "flow"
            wins_flow = compile_layout_to_imgui_windows(hud_doc, {"wave": 3})
            self.assertEqual(len(wins_flow), 1)
            self.assertEqual(len(wins_flow[0][1]["widgets"]), 2)

            # 3. QtUIDesignerPage 实例化、添加控件、切换锚点保持坐标、撤销/重做、保存与外部修改冲突守卫
            app = QApplication.instance() or QApplication([])
            cfg = StudioConfig(project_dir=str(proj), tools_dir=str(STUDIO_ROOT.parent), map_name="demo")
            page = QtUIDesignerPage(get_cfg=lambda: cfg)
            page.reload(force=True)
            init_count = len(page._doc["widgets"])
            page._add_widget("button")
            self.assertEqual(len(page._doc["widgets"]), init_count + 1)
            added_id = page._selected_id
            panel_rects = page._compute_panel_rects()
            before_abs = page._compute_abs_rect(page._find_node(added_id), panel_rects)
            page._change_node_anchor(added_id, "bottom_right")
            after_abs = page._compute_abs_rect(page._find_node(added_id), page._compute_panel_rects())
            self.assertAlmostEqual(before_abs[0], after_abs[0], places=1)
            self.assertAlmostEqual(before_abs[1], after_abs[1], places=1)

            page.undo()
            self.assertEqual(page._find_node(added_id)["anchor"], "top_left")
            page.redo()
            self.assertEqual(page._find_node(added_id)["anchor"], "bottom_right")

            self.assertTrue(page.save_now())
            self.assertFalse(page._dirty)

            # 模拟外部修改：干净状态自动热加载
            cur_f = page._current_file
            self.assertIsNotNone(cur_f)
            ext_doc = load_layout_file(cur_f)
            ext_doc["name"] = "AI外部更新名称"
            save_layout_file(cur_f, ext_doc)
            page._suppress_watcher = False
            page._handle_external_change()
            self.assertEqual(page._doc["name"], "AI外部更新名称")

            # 脏状态外部修改 -> 弹出冲突条不覆盖本地
            page._set_dirty(True)
            page._handle_external_change()
            self.assertFalse(page.conflict_bar.isHidden())

            # 4. 3D 模型控件、全部 7 套预制控件 (Prefabs)、事件/数据绑定提取与模拟数据更新校验
            from war3py_studio.ui_designer.schema import PREFAB_META, extract_layout_bindings

            page._add_widget("model3d")
            m3d_node = page._find_node(page._selected_id)
            self.assertEqual(m3d_node["type"], "model3d")
            self.assertIn(".mdx", m3d_node["props"]["path"].lower())
            m3d_wins = compile_layout_to_imgui_windows(page._doc)
            self.assertTrue(any(w["type"] == "model3d" for _, spec in m3d_wins for w in spec.get("widgets", [])))

            for pkey in PREFAB_META:
                before_n = len(page._doc["widgets"])
                page._add_prefab(pkey)
                self.assertGreater(len(page._doc["widgets"]), before_n)

            bindings = extract_layout_bindings(page._doc)
            self.assertIn("boss_hp_ratio", bindings["data_keys"])
            self.assertIn("show_boss", bindings["visible_keys"])
            self.assertTrue(any(a["mode"] == "close_self" for a in bindings["actions"]))
            self.assertTrue(any(a["mode"] == "sync" for a in bindings["actions"]))

            page._set_mock_value("boss_hp_ratio", 0.33)
            self.assertAlmostEqual(page._doc["preview_data"]["boss_hp_ratio"], 0.33, places=2)

            # 5. 独立图片控件、外部图片自动归档到 assets/ui/ 与画布拖图生成
            from PIL import Image as _PilImg

            ext_png = proj / "external_banner.png"
            _PilImg.new("RGBA", (320, 160), (220, 170, 60, 255)).save(ext_png)
            page._on_canvas_image_dropped(str(ext_png), 960.0, 540.0)
            img_node = page._find_node(page._selected_id)
            self.assertEqual(img_node["type"], "image")
            self.assertEqual(img_node["props"]["path"], "assets/ui/external_banner.png")
            self.assertTrue((proj / "assets" / "ui" / "external_banner.png").is_file())
            img_wins = compile_layout_to_imgui_windows(page._doc, project_root=proj)
            self.assertTrue(
                any(
                    "external_banner.png" in str(spec.get("bg_texture", ""))
                    or any("external_banner.png" in str(w.get("path", "")) for w in spec.get("widgets", []))
                    for _, spec in img_wins
                ),
                "Expected image widget to compile with external_banner.png",
            )

            # 6. Figma 级画布能力：智能磁吸、Ctrl+D 整组克隆、多选等距分布/同宽、打组到面板、项目事件扫描
            from war3py_studio.ui_designer.schema import scan_project_ui_events

            (proj / "src" / "demo_ui.py").write_text(
                'ui_sync.on("my_map:upgrade", lambda p, d: None)\nview.on("my_map:open_bag", lambda e: None)\n',
                encoding="utf-8",
            )
            scanned_evs = dict(scan_project_ui_events(proj))
            self.assertEqual(scanned_evs.get("my_map:upgrade"), "sync")
            self.assertEqual(scanned_evs.get("my_map:open_bag"), "callback")

            sx, _sy = page._smart_snap_position(img_node["id"], 3.0, 200.0, img_node["w"], img_node["h"])
            self.assertAlmostEqual(sx, 0.0, places=1)
            self.assertGreater(len(page.canvas_view._guide_v), 0)

            before_dup = len(page._doc["widgets"])
            page._selected_id = img_node["id"]
            page.scene.clearSelection()
            page._items_by_id[img_node["id"]].setSelected(True)
            page.duplicate_selected()
            self.assertEqual(len(page._doc["widgets"]), before_dup + 1)

            # 添加 3 个按钮测试水平均分、同宽与打组到新面板
            b_ids = []
            for bx, bw in ((100.0, 80.0), (260.0, 120.0), (500.0, 100.0)):
                page._selected_id = ""
                page.scene.clearSelection()
                page._add_widget("button")
                bn = page._find_node(page._selected_id)
                bn["x"], bn["y"], bn["w"], bn["h"] = bx, 300.0, bw, 36.0
                b_ids.append(bn["id"])
            page._rebuild_scene_and_tree()
            page.scene.clearSelection()
            for bid in b_ids:
                page._items_by_id[bid].setSelected(True)
            page.match_selected_size("w")
            self.assertEqual({page._find_node(bid)["w"] for bid in b_ids}, {page._find_node(b_ids[0])["w"]})
            page.scene.clearSelection()
            for bid in b_ids:
                page._items_by_id[bid].setSelected(True)
            page.distribute_selected("h")
            xs_sorted = sorted(page._find_node(bid)["x"] for bid in b_ids)
            self.assertAlmostEqual(xs_sorted[1] - xs_sorted[0], xs_sorted[2] - xs_sorted[1], places=1)
            page.scene.clearSelection()
            for bid in b_ids:
                page._items_by_id[bid].setSelected(True)
            page.group_selected_into_panel()
            new_pid = page._selected_id
            self.assertEqual(page._find_node(new_pid)["type"], "panel")
            self.assertTrue(all(page._find_node(bid)["parent"] == new_pid for bid in b_ids))

            # 7. 高级控件 (button_row/tabs/grid/minimap)、主题一键换肤、自定义预制体、Python View 类生成与 15679 双向联调
            import ast as _ast
            from war3py_studio.ui_designer.schema import (
                UI_THEMES,
                apply_theme_to_doc,
                delete_user_prefab,
                generate_python_view_code,
                instantiate_user_prefab,
                load_user_prefabs,
                save_user_prefab,
            )

            for adv_wt in ("button_row", "tabs", "grid", "minimap"):
                page._selected_id = ""
                page._add_widget(adv_wt)
                self.assertEqual(page._find_node(page._selected_id)["type"], adv_wt)

            adv_wins = compile_layout_to_imgui_windows(page._doc, project_root=proj)
            compiled_types = {w["type"] for _, spec in adv_wins for w in spec.get("widgets", [])}
            for adv_wt in ("button_row", "tabs", "grid", "minimap"):
                self.assertIn(adv_wt, compiled_types)

            # 一键换肤 + 持久化保留 theme
            apply_theme_to_doc(page._doc, "xianxia")
            self.assertEqual(page._doc["theme"], "xianxia")
            self.assertTrue(page.save_now())
            self.assertEqual(load_layout_file(page._current_file)["theme"], "xianxia")

            # 自动生成完整 Python View 类并通过 AST 语法检查
            view_code = generate_python_view_code(page._doc)
            _ast.parse(view_code)
            self.assertIn("class ", view_code)
            self.assertIn("load_ui_layout", view_code)

            # 自定义预制体保存、加载、实例化与删除
            pf_dir = proj / "user_prefabs"
            save_user_prefab(pf_dir, "我的商店卡", [page._find_node(new_pid)], {"gold": 999})
            loaded_pfs = load_user_prefabs(pf_dir)
            self.assertEqual(len(loaded_pfs), 1)
            pf_info = next(iter(loaded_pfs.values()))
            pf_nodes, pf_data = instantiate_user_prefab(pf_info, {w["id"] for w in page._doc["widgets"]})
            self.assertEqual(len(pf_nodes), 1)
            self.assertEqual(pf_data.get("gold"), 999)
            self.assertTrue(delete_user_prefab(pf_dir, pf_info["key"]))

            # 15679 双向联调：收到局内真实数据回传 + 收到局内点击回显高亮 + 多比例切换
            page._on_live_ack({"type": "ui_game_data", "data": {"gold": 8888, "hp_ratio": 0.55}})
            self.assertEqual(page._doc["preview_data"]["gold"], 8888)
            page._on_live_ack({"type": "ui_live_event", "action": page._find_node(b_ids[0])["action"]})
            self.assertTrue(getattr(page._items_by_id[b_ids[0]], "_live_flash", False))
            page.canvas_view.set_aspect_mode("4:3")
            self.assertEqual(page.canvas_view._aspect_mode, "4:3")

            # 8. 树形分组 Z 序防穿层（上层面板必须严格高于下层面板及其全部子控件）+ 整套 UI 导出/导入 (.w3ui.zip)
            from war3py_studio.ui_designer.schema import (
                export_all_views_to_project,
                export_ui_bundle_zip,
                import_ui_bundle_zip,
            )

            z_doc = create_template_doc("blank", "z_check")
            page._doc = z_doc
            page._rebuild_scene_and_tree()
            page._add_prefab("hero_card")  # 新面板叠加在 main_panel 之上
            p1_z = page._items_by_id["main_panel"].zValue()
            p1_btn_z = page._items_by_id["ok_btn"].zValue()
            p2_z = page._items_by_id["hero_card"].zValue()
            p2_m3d_z = page._items_by_id["hero_m3d"].zValue()
            self.assertLess(p1_z, p1_btn_z)
            self.assertLess(p1_btn_z, p2_z)  # 关键：下层面板的按钮绝不穿透上层面板！
            self.assertLess(p2_z, p2_m3d_z)

            # ImGui 单窗口编译输出顺序必须满足严格分组：main_panel（含 pos 子控件）先于 hero_card（含 pos 子控件）
            z_compiled = compile_layout_to_imgui_windows(page._doc)
            z_wins = [wid for wid, _ in z_compiled]
            self.assertEqual(len(z_wins), 2, f"Expected 2 single-window panels, got: {z_wins}")
            self.assertTrue(z_wins[0].endswith("__main_panel"))
            self.assertTrue(z_wins[1].endswith("__hero_card"))
            p1_kids = z_compiled[0][1]["widgets"]
            p2_kids = z_compiled[1][1]["widgets"]
            self.assertTrue(any(w["id"] == "ok_btn" and "pos" in w for w in p1_kids))
            self.assertTrue(any(w["id"] == "hero_m3d" and "pos" in w for w in p2_kids))

            # 降低 hero_card 优先级 -> main_panel 及其子控件整组翻到最前
            page._selected_id = "hero_card"
            page._move_selected_order(-1)
            self.assertGreater(page._items_by_id["main_panel"].zValue(), page._items_by_id["hero_m3d"].zValue())

            # 整套 UI 导出为 .w3ui.zip 并导入到一个全新空项目
            all_v = export_all_views_to_project(proj)
            self.assertGreaterEqual(all_v["layout_count"], 1)
            self.assertTrue((proj / "src" / "gameplay" / "ui" / "ui_bundle.py").is_file())
            _ast.parse((proj / "src" / "gameplay" / "ui" / "ui_bundle.py").read_text(encoding="utf-8"))

            bundle_zip = proj / "my_ui_suite.w3ui.zip"
            exp_res = export_ui_bundle_zip(proj, bundle_zip, include_views=True)
            self.assertGreaterEqual(exp_res["layout_count"], 1)
            self.assertGreaterEqual(exp_res["asset_count"], 1)
            self.assertTrue(bundle_zip.is_file())

            fresh_proj = proj / "fresh_project"
            fresh_proj.mkdir()
            imp_res = import_ui_bundle_zip(fresh_proj, bundle_zip, import_views=True)
            self.assertEqual(imp_res["layout_count"], exp_res["layout_count"])
            self.assertEqual(imp_res["asset_count"], exp_res["asset_count"])
            self.assertTrue((fresh_proj / "src" / "gameplay" / "ui" / "ui_bundle.py").is_file())
            self.assertTrue((fresh_proj / "assets" / "ui" / "external_banner.png").is_file())

            # 9. P0/P1/P2 全套新能力验证：九宫格、子控件皮肤贴图、嵌套容器/clip_box、表单控件、60控件单窗口编译、
            #    src/assets 兼容、抓局内场景 ui_live_scene、多布局叠层参考、一键碰撞/越界红框审计
            from PySide6.QtGui import QImage as _QImg, QPainter as _QPainter
            from war3py_studio.ui_designer.schema import (
                audit_layout_geometry,
                collect_layout_asset_paths,
                compute_all_abs_rects,
                convert_imgui_windows_to_layout_doc,
                create_default_widget,
                normalize_layout_doc,
                parse_slice_insets,
            )

            # P0-1: 九宫格切边解析（像素 / 归一化比例 / 超限防倒置）
            self.assertEqual(parse_slice_insets(None, [16, 12, 16, 12], 128, 64), (16.0, 12.0, 16.0, 12.0))
            self.assertEqual(parse_slice_insets([0.25, 0.25, 0.25, 0.25], None, 200, 100), (50.0, 25.0, 50.0, 25.0))
            sl, st, sr, sb = parse_slice_insets(None, [80, 80, 80, 80], 100, 100)
            self.assertLess(sl + sr, 100.0)

            # P1-6: 同时准备 assets/ 与 src/assets/ 贴图
            skin_dir = proj / "src" / "assets" / "ui_skin"
            skin_dir.mkdir(parents=True, exist_ok=True)
            for fn in ("panel_9s.png", "btn_skin.png", "tab_act.png", "banner_bg.png", "slot_bg.png", "slot_frame.png", "bar_fill.png", "card_bg.png", "ic_sword.png"):
                _PilImg.new("RGBA", (64, 64), (180, 130, 50, 255)).save(skin_dir / fn)

            p_root = create_default_widget("panel", "skin_panel", x=100, y=100, w=820, h=520)
            p_root["props"].update({"bg_texture": "src/assets/ui_skin/panel_9s.png", "bg_slice_px": [16, 16, 16, 16]})
            c_box = create_default_widget("clip_box", "scroll_box", x=20, y=60, w=360, h=220, parent_id="skin_panel")
            c_box["props"].update({"scroll": True, "border": True, "bg_texture": "src/assets/ui_skin/panel_9s.png", "bg_slice_px": [12, 12, 12, 12]})
            p_nested = create_default_widget("panel", "inner_panel", x=10, y=10, w=320, h=140, parent_id="scroll_box")
            w_chk = create_default_widget("checkbox", "chk_auto", x=12, y=12, w=160, h=28, parent_id="inner_panel")
            w_sld = create_default_widget("slider", "sld_vol", x=12, y=48, w=240, h=28, parent_id="inner_panel")
            w_inp = create_default_widget("input_text", "inp_name", x=12, y=84, w=240, h=30, parent_id="inner_panel")
            w_hdr = create_default_widget("header_banner", "hdr_s", x=20, y=12, w=780, h=34, parent_id="skin_panel")
            w_hdr["props"].update({"bg_texture": "src/assets/ui_skin/banner_bg.png", "bg_slice_px": [14, 6, 14, 6], "icon": "src/assets/ui_skin/ic_sword.png"})
            w_btn = create_default_widget("button", "btn_s", x=400, y=60, w=160, h=40, parent_id="skin_panel")
            w_btn["props"].update({"bg_texture": "src/assets/ui_skin/btn_skin.png", "bg_slice_px": [12, 8, 12, 8], "icon": "src/assets/ui_skin/ic_sword.png"})
            w_slot = create_default_widget("icon_slot", "slot_s", x=580, y=60, w=64, h=64, parent_id="skin_panel")
            w_slot["props"].update({"path": "src/assets/ui_skin/ic_sword.png", "bg_texture": "src/assets/ui_skin/slot_bg.png", "frame_texture": "src/assets/ui_skin/slot_frame.png", "hotkey": "Q"})
            w_bar = create_default_widget("progress", "bar_s", x=400, y=132, w=360, h=24, parent_id="skin_panel")
            w_bar["props"].update({"bg_texture": "src/assets/ui_skin/panel_9s.png", "fill_texture": "src/assets/ui_skin/bar_fill.png", "bg_slice_px": [8, 4, 8, 4]})
            w_brow = create_default_widget("button_row", "brow_s", x=400, y=168, w=360, h=34, parent_id="skin_panel")
            w_brow["props"]["bg_texture"] = "src/assets/ui_skin/btn_skin.png"
            w_tabs = create_default_widget("tabs", "tabs_s", x=400, y=212, w=360, h=32, parent_id="skin_panel")
            w_tabs["props"].update({"bg_texture": "src/assets/ui_skin/btn_skin.png", "active_bg_texture": "src/assets/ui_skin/tab_act.png"})
            w_grid = create_default_widget("grid", "grid_s", x=20, y=300, w=760, h=180, parent_id="skin_panel")
            w_grid["props"].update({"card_bg_texture": "src/assets/ui_skin/card_bg.png", "btn_bg_texture": "src/assets/ui_skin/btn_skin.png"})
            w_grid["props"]["cards"][0]["icon"] = "src/assets/ui_skin/ic_sword.png"
            w_grid["props"]["cards"][0]["banner"] = "src/assets/ui_skin/banner_bg.png"

            rich_doc = normalize_layout_doc({
                "id": "rich_p0",
                "name": "富皮肤与嵌套容器测试",
                "widgets": [p_root, c_box, p_nested, w_chk, w_sld, w_inp, w_hdr, w_btn, w_slot, w_bar, w_brow, w_tabs, w_grid],
            })
            # 递归绝对坐标计算验证：inner_panel -> chk_auto = (100+20+10+12, 100+60+10+12) = (142, 182)
            all_r = compute_all_abs_rects(rich_doc["widgets"])
            self.assertEqual(all_r["chk_auto"][:2], (142.0, 182.0))

            # 单窗口编译验证：整个嵌套树 + 12 个控件仅编译为 1 个 ImGui 窗口！
            rich_wins = compile_layout_to_imgui_windows(rich_doc, project_root=proj)
            self.assertEqual(len(rich_wins), 1)
            win0 = rich_wins[0][1]
            self.assertEqual(win0["bg_slice_px"], [16.0, 16.0, 16.0, 16.0])
            cbox_c = next(w for w in win0["widgets"] if w["id"] == "scroll_box")
            self.assertEqual(cbox_c["type"], "clip_box")
            self.assertEqual(cbox_c["pos"], [20.0, 60.0])
            inner_c = next(w for w in cbox_c["children"] if w["id"] == "inner_panel")
            self.assertEqual(inner_c["type"], "clip_box")
            form_types = {w["type"] for w in inner_c["children"]}
            self.assertEqual(form_types, {"checkbox", "slider", "input_text"})

            # 60 控件 free 面板压测：必须只生成 1 个 ImGui 窗口（而非 61 个微窗口）
            big_widgets = [create_default_widget("panel", "big_p", x=40, y=40, w=1200, h=700)]
            for i in range(60):
                big_widgets.append(create_default_widget("button", f"b_{i}", x=(i % 10) * 110 + 12, y=(i // 10) * 60 + 12, w=100, h=40, parent_id="big_p"))
            big_wins = compile_layout_to_imgui_windows({"id": "big60", "widgets": big_widgets})
            self.assertEqual(len(big_wins), 1)
            self.assertEqual(len(big_wins[0][1]["widgets"]), 60)
            self.assertTrue(all("pos" in w for w in big_wins[0][1]["widgets"]))

            # collect_layout_asset_paths 同时收集 src/assets/ 与 assets/ 贴图（含子列表）
            collected_assets = collect_layout_asset_paths(rich_doc)
            self.assertIn("src/assets/ui_skin/panel_9s.png", collected_assets)
            self.assertIn("src/assets/ui_skin/slot_frame.png", collected_assets)
            self.assertIn("src/assets/ui_skin/tab_act.png", collected_assets)
            self.assertIn("src/assets/ui_skin/ic_sword.png", collected_assets)

            # 离屏渲染全部 19 种控件 + 9-slice 贴图，确保零崩溃
            page._doc = rich_doc
            page._rebuild_scene_and_tree()
            # 级联显隐校验：隐藏顶层 panel 时，其嵌套 clip_box / inner_panel / checkbox 必须全部联动隐藏；全显后全部恢复
            page.toggle_widget_visibility("skin_panel")
            self.assertFalse(page._items_by_id["skin_panel"].isVisible())
            self.assertFalse(page._items_by_id["scroll_box"].isVisible())
            self.assertFalse(page._items_by_id["inner_panel"].isVisible())
            self.assertFalse(page._items_by_id["chk_auto"].isVisible())
            page.show_all_widgets()
            self.assertTrue(page._items_by_id["skin_panel"].isVisible())
            self.assertTrue(page._items_by_id["chk_auto"].isVisible())
            off_img = _QImg(1200, 720, _QImg.Format.Format_ARGB32)
            off_img.fill(0)
            qp = _QPainter(off_img)
            page.scene.render(qp, source=page.scene.sceneRect())
            qp.end()

            # P1-5: 15679 ui_live_scene 抓回并反转为设计器文档
            live_snapshot = {
                "ig_match_hud": {
                    "title": "战况条", "x": 670, "y": 78, "w": 580, "h": 62, "no_titlebar": True,
                    "widgets": [
                        {"type": "stat_row", "left": "第 1/15 波", "right": "存活: 0"},
                        {"type": "progress", "id": "base_hp", "value": 0.9, "overlay": "90%"},
                    ],
                },
                "ig_shop": {
                    "title": "圣域工坊", "x": 420, "y": 180, "w": 1080, "h": 620,
                    "bg_texture": str(skin_dir / "panel_9s.png"), "bg_slice_px": [16, 16, 16, 16],
                    "widgets": [
                        {"type": "checkbox", "id": "auto_buy", "label": "自动合成", "checked": True, "pos": [24, 24]},
                        {"type": "slider", "id": "qty", "label": "数量", "value": 5, "min": 1, "max": 10, "pos": [24, 64]},
                    ],
                },
            }
            conv_doc = convert_imgui_windows_to_layout_doc(live_snapshot, project_root=proj)
            conv_by_id = {w["id"]: w for w in conv_doc["widgets"]}
            self.assertIn("ig_match_hud", conv_by_id)
            self.assertIn("ig_shop", conv_by_id)
            self.assertEqual(conv_by_id["ig_shop"]["props"]["bg_texture"], "src/assets/ui_skin/panel_9s.png")
            self.assertEqual(conv_by_id["auto_buy"]["type"], "checkbox")
            self.assertEqual((conv_by_id["auto_buy"]["x"], conv_by_id["auto_buy"]["y"]), (24.0, 24.0))
            page._on_live_ack({"type": "ui_live_scene", "windows": live_snapshot})
            self.assertIn("ig_shop", {w["id"] for w in page._doc["widgets"]})

            # P2-8 & P2-9: 多布局叠层参考 + 一键碰撞/越界红框审计
            ref_hud_file = proj / "src" / "ui_layouts" / "ref_hud_top.ui.json"
            save_layout_file(ref_hud_file, create_template_doc("hud_top_bar", "ref_hud_top"))
            audit_doc = normalize_layout_doc({
                "id": "audit_demo",
                "widgets": [
                    create_default_widget("panel", "p_bad", x=650, y=50, w=600, h=200),  # 遮挡顶部 ref_hud_top
                    create_default_widget("button", "b_ov1", x=20, y=20, w=120, h=40, parent_id="p_bad"),
                    create_default_widget("button", "b_ov2", x=80, y=30, w=120, h=40, parent_id="p_bad"),  # 与 b_ov1 重叠
                    create_default_widget("button", "b_out", x=550, y=20, w=120, h=40, parent_id="p_bad"),  # 超出父面板 p_bad
                    create_default_widget("text", "t_oob", x=1880, y=20, w=120, h=28),  # 超出 1920 画布右界
                ],
            })
            page._doc = audit_doc
            page._toggle_ref_layout(ref_hud_file, True)
            self.assertEqual(len(page._ref_docs_cache), 1)
            issues = page.run_geometry_audit(show_summary=True)
            kinds = {iss["kind"] for iss in issues}
            self.assertIn("out_of_bounds", kinds)
            self.assertIn("parent_overflow", kinds)
            self.assertIn("overlap", kinds)
            self.assertIn("ref_overlap", kinds)

            page.close()
            app.processEvents()

    def test_runtime_u16_layout_loader_live_preview(self) -> None:
        import importlib.util
        import types

        # 构造轻量 stub ui.u14_imgui_bridge，验证 u16_layout_loader.py 独立运行与 15679 实时联调清理旧窗口
        class _DummyOverlay:
            def __init__(self) -> None:
                self.windows: dict[str, dict] = {}
                self.flushed = 0
                self.handlers: list = []

            def set_window(self, wid: str, spec: dict) -> None:
                self.windows[wid] = spec

            def remove_window(self, wid: str) -> None:
                self.windows.pop(wid, None)

            def flush(self) -> bool:
                self.flushed += 1
                return True

            def on_action(self, prefix: str, fn) -> None:
                self.handlers.append((prefix, fn))

            def off_action(self, fn) -> None:
                self.handlers = [(p, f) for p, f in self.handlers if f is not fn]

        dummy = _DummyOverlay()
        fake_ui_pkg = types.ModuleType("ui")
        fake_bridge = types.ModuleType("ui.u14_imgui_bridge")
        fake_bridge.imgui_overlay = dummy  # type: ignore[attr-defined]
        saved_ui = sys.modules.get("ui")
        saved_bridge = sys.modules.get("ui.u14_imgui_bridge")
        sys.modules["ui"] = fake_ui_pkg
        sys.modules["ui.u14_imgui_bridge"] = fake_bridge
        try:
            loader_path = STUDIO_ROOT / "tools" / "templates" / "project_base" / "ui" / "u16_layout_loader.py"
            spec = importlib.util.spec_from_file_location("u16_layout_loader_test", loader_path)
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)

            from war3py_studio.ui_designer.schema import create_template_doc

            doc = create_template_doc("quick_bar", "qb_live")
            n1 = mod.apply_live_preview("qb_live", doc)
            self.assertEqual(n1, 1)  # 单窗口绝对定位编译（1 面板窗口内含 6 个 pos 按钮）
            self.assertEqual(len(dummy.windows), 1)
            win_spec = next(iter(dummy.windows.values()))
            self.assertEqual(len(win_spec["widgets"]), 6)
            self.assertTrue(all("pos" in w for w in win_spec["widgets"]))
            self.assertEqual(dummy.flushed, 1)

            # 删掉 2 个按钮再次实时推送 -> 窗口内控件数量同步缩减为 4
            doc["widgets"] = doc["widgets"][:-2]
            n2 = mod.apply_live_preview("qb_live", doc)
            self.assertEqual(n2, 1)
            self.assertEqual(len(next(iter(dummy.windows.values()))["widgets"]), 4)

            removed = mod.remove_live_preview("qb_live")
            self.assertEqual(removed, 1)
            self.assertEqual(len(dummy.windows), 0)

            # 测试 load_all_ui_layouts + 自动磁盘热重载（保留业务数据）
            import os as _os
            from war3py_studio.ui_designer.schema import save_layout_file

            with tempfile.TemporaryDirectory(prefix="w3ui_suite_") as td:
                ldir = Path(td)
                doc1 = create_template_doc("hud_top_bar", "hud_main")
                p1 = ldir / "hud_main.ui.json"
                save_layout_file(p1, doc1)

                suite = mod.load_all_ui_layouts(layouts_dir=ldir, auto_show=("hud_main",), auto_watch=False)
                self.assertEqual(suite.layout_ids, ["hud_main"])
                suite.set_data("hud_main", wave=11)
                self.assertEqual(suite["hud_main"]._data["wave"], 11)
                # 重复设置相同值触发脏检查早退（不额外增加 flush/重复重编译）
                before_n = len(dummy.windows)
                suite.set_data("hud_main", wave=11)
                self.assertEqual(len(dummy.windows), before_n)

                # 外部修改磁盘上的 hud_main.ui.json + 新增 second.ui.json -> poll_disk_changes 自动热重载并保留 wave=11
                doc1["widgets"][1]["props"]["left"] = "热重载新标题 第 {{wave}} 波"
                save_layout_file(p1, doc1)
                st = p1.stat()
                _os.utime(p1, ns=(st.st_atime_ns, st.st_mtime_ns + 20_000_000))
                save_layout_file(ldir / "second.ui.json", create_template_doc("blank", "second"))

                cnt = suite.poll_disk_changes()
                self.assertEqual(cnt, 2)
                self.assertEqual(suite.layout_ids, ["hud_main", "second"])
                self.assertEqual(suite["hud_main"]._data["wave"], 11)
                self.assertTrue(any("热重载新标题 第 11 波" in str(spec) for spec in dummy.windows.values()))
                suite.destroy_all()
        finally:
            if saved_ui is not None:
                sys.modules["ui"] = saved_ui
            else:
                sys.modules.pop("ui", None)
            if saved_bridge is not None:
                sys.modules["ui.u14_imgui_bridge"] = saved_bridge
            else:
                sys.modules.pop("ui.u14_imgui_bridge", None)


    def test_studio_bridge_pull_hero_and_live_scene(self) -> None:
        import importlib.util
        import types

        bridge_path = STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils" / "studio_bridge.py"
        spec = importlib.util.spec_from_file_location("studio_bridge_test_mod", bridge_path)
        assert spec is not None and spec.loader is not None
        bmod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bmod)

        sent: list[dict] = []
        bmod._broadcast = lambda payload: sent.append(payload)

        class _FakeUnit:
            def __init__(self, name: str, owner_id: int = 0) -> None:
                self.name = name
                self.owner_id = owner_id
                self.is_hero = True
                self.is_destroyed = False
                self.life = 3200.0
                self.max_life = 4000.0
                self.mana = 450.0
                self.max_mana = 900.0
                self.level = 15

        class _FakePlayer:
            id = 0
            gold = 9999
            lumber = 555

            @classmethod
            def local(cls):
                return cls()

        class _OMAllOf:
            @classmethod
            def all_of(cls, t):
                return [_FakeUnit("圣光骑士")] if t is _FakeUnit else []

        class _OMLegacy:
            @classmethod
            def get_all_units(cls):
                return [_FakeUnit("旧接口剑圣")]

        class _FakeOverlay:
            _windows = {"ig_hud": {"title": "主HUD", "x": 100, "y": 40, "w": 500, "h": 80, "widgets": []}}

        saved = {k: sys.modules.get(k) for k in ("core", "core.m10_player", "core.m04_object_manager", "core.m12_unit", "ui", "ui.u14_imgui_bridge")}
        try:
            m_core = types.ModuleType("core")
            m_player = types.ModuleType("core.m10_player")
            m_player.Player = _FakePlayer  # type: ignore[attr-defined]
            m_om = types.ModuleType("core.m04_object_manager")
            m_om.ObjectManager = _OMAllOf  # type: ignore[attr-defined]
            m_unit = types.ModuleType("core.m12_unit")
            m_unit.Unit = _FakeUnit  # type: ignore[attr-defined]
            m_ui = types.ModuleType("ui")
            m_ig = types.ModuleType("ui.u14_imgui_bridge")
            m_ig.imgui_overlay = _FakeOverlay()  # type: ignore[attr-defined]
            sys.modules["core"] = m_core
            sys.modules["core.m10_player"] = m_player
            sys.modules["core.m04_object_manager"] = m_om
            sys.modules["core.m12_unit"] = m_unit
            sys.modules["ui"] = m_ui
            sys.modules["ui.u14_imgui_bridge"] = m_ig

            # 1. 测试 ObjectManager.all_of(Unit)
            sent.clear()
            bmod._handle_ui_pull_game_data()
            self.assertEqual(sent[-1]["type"], "ui_game_data")
            self.assertEqual(sent[-1]["data"]["hero_name"], "圣光骑士")
            self.assertEqual(sent[-1]["data"]["gold"], 9999)
            self.assertAlmostEqual(sent[-1]["data"]["hp_ratio"], 0.8, places=2)

            # 2. 测试兼容旧版 ObjectManager.get_all_units()
            m_om.ObjectManager = _OMLegacy  # type: ignore[attr-defined]
            sent.clear()
            bmod._handle_ui_pull_game_data()
            self.assertEqual(sent[-1]["data"]["hero_name"], "旧接口剑圣")

            # 3. 测试 ui_pull_live_scene 抓回 imgui_overlay._windows
            sent.clear()
            bmod._handle_ui_pull_live_scene()
            self.assertEqual(sent[-1]["type"], "ui_live_scene")
            self.assertEqual(sent[-1]["count"], 1)
            self.assertIn("ig_hud", sent[-1]["windows"])
        finally:
            for k, old in saved.items():
                if old is not None:
                    sys.modules[k] = old
                else:
                    sys.modules.pop(k, None)

    def test_release_ui_pipeline_and_inplace_live_binding(self) -> None:
        import importlib.util
        import json
        import os as _os
        import types
        from PIL import Image as _PilImg

        from war3py_studio.runner import (
            _build_release_war3map_py,
            _read_template_version,
            _stage_release_scripts,
            preflight_check_ui_assets,
        )
        from war3py_studio.ui_designer.schema import create_default_widget, create_template_doc, save_layout_file

        # 1. P0: _stage_release_scripts 自动补齐 ui_layouts/__init__.py，_build_release_war3map_py 注入 WAR3PY_RELEASE 与 WAR3PY_UI_LAYOUTS_DIR
        with tempfile.TemporaryDirectory(prefix="w3ui_rel_") as td:
            proj = Path(td)
            src = proj / "src"
            (src / "ui_layouts").mkdir(parents=True)
            (src / "assets" / "ui_skin_v2").mkdir(parents=True)
            (src / "assets" / "ui_icons").mkdir(parents=True)
            (src / "assets" / "cursors").mkdir(parents=True)
            (proj / "assets" / "ui").mkdir(parents=True)

            _PilImg.new("RGBA", (32, 32), (200, 160, 60, 255)).save(src / "assets" / "ui_skin_v2" / "panel.png")
            _PilImg.new("RGBA", (32, 32), (100, 200, 120, 255)).save(src / "assets" / "ui_icons" / "used_by_py.png")
            _PilImg.new("RGBA", (32, 32), (80, 80, 80, 255)).save(src / "assets" / "ui_skin_v2" / "orphan_unused.png")
            _PilImg.new("RGBA", (32, 32), (255, 255, 255, 255)).save(src / "assets" / "cursors" / "cur_normal.png")
            (src / "assets" / "cursors" / "cursors.json").write_text('{"normal": {"icon": "assets/cursors/cur_normal.png"}}\n', encoding="utf-8")
            (src / "demo.py").write_text('ICON = "src/assets/ui_icons/used_by_py.png"\n', encoding="utf-8")

            p_node = create_default_widget("panel", "ig_shop", x=120, y=90, w=600, h=400)
            p_node["props"]["bg_texture"] = "src/assets/ui_skin_v2/panel.png"
            b_miss = create_default_widget("button", "b_miss", x=20, y=20, w=120, h=36, parent_id="ig_shop")
            b_miss["props"]["bg_texture"] = "src/assets/ui_skin_v2/not_exist.png"
            save_layout_file(src / "ui_layouts" / "shop.ui.json", {"id": "shop", "name": "商店", "widgets": [p_node, b_miss]})

            # staging 必须自动补齐 ui_layouts/__init__.py
            stage = proj / "_stage"
            _stage_release_scripts(proj, src, stage, on_log=lambda _l, _m: None)
            self.assertTrue((stage / "ui_layouts" / "__init__.py").is_file())
            self.assertTrue((stage / "ui_layouts" / "shop.ui.json").is_file())

            # 发布版 war3map.py 注入 WAR3PY_RELEASE 与 WAR3PY_UI_LAYOUTS_DIR
            rel_entry = _build_release_war3map_py("测试图", "1.0.001", has_src_assets=True)
            self.assertIn('os.environ["WAR3PY_RELEASE"] = "1"', rel_entry)
            self.assertIn('WAR3PY_UI_LAYOUTS_DIR', rel_entry)

            # 2. P1: 发布前 UI 资产预检（检出缺图 + 检出孤儿贴图，不误报 .py / .ui.json / cursors.json 已引用贴图）
            logs: list[str] = []
            pf = preflight_check_ui_assets(proj, src, on_log=lambda lvl, msg: logs.append(f"[{lvl}] {msg}"))
            self.assertEqual(pf["layout_count"], 1)
            self.assertEqual(pf["missing_assets"], [("shop.ui.json", "src/assets/ui_skin_v2/not_exist.png")])
            self.assertIn("src/assets/ui_skin_v2/orphan_unused.png", pf["orphan_assets"])
            self.assertNotIn("src/assets/ui_skin_v2/panel.png", pf["orphan_assets"])
            self.assertNotIn("src/assets/ui_icons/used_by_py.png", pf["orphan_assets"])
            self.assertNotIn("src/assets/cursors/cur_normal.png", pf["orphan_assets"])

            # 3. P0: 版本守卫（高版本不被低版本回滚）
            self.assertEqual(_read_template_version("_LOADER_TEMPLATE_VERSION = 3\n"), 3)
            self.assertEqual(_read_template_version("# legacy file\n"), 0)

            # 4. 加载 u16_layout_loader.py 验证 WAR3PY_ASSETS_DIR 剥离前缀、WAR3PY_UI_LAYOUTS_DIR、importlib.resources 回退与原地联调防重影
            class _DummyOverlay:
                def __init__(self) -> None:
                    self._windows: dict[str, dict] = {}
                    self.flushed = 0
                    self.handlers: list = []

                def set_window(self, wid: str, spec: dict) -> None:
                    self._windows[wid] = dict(spec)

                def remove_window(self, wid: str) -> None:
                    self._windows.pop(wid, None)

                def flush(self) -> bool:
                    self.flushed += 1
                    return True

                def on_action(self, prefix: str, fn) -> None:
                    self.handlers.append((prefix, fn))

                def off_action(self, fn) -> None:
                    self.handlers = [(p, f) for p, f in self.handlers if f is not fn]

            dummy = _DummyOverlay()
            fake_ui_pkg = types.ModuleType("ui")
            fake_bridge = types.ModuleType("ui.u14_imgui_bridge")
            fake_bridge.imgui_overlay = dummy  # type: ignore[attr-defined]
            saved_mods = {k: sys.modules.get(k) for k in ("ui", "ui.u14_imgui_bridge", "ui_layouts")}
            saved_env = {k: _os.environ.get(k) for k in ("WAR3PY_ASSETS_DIR", "WAR3PY_UI_LAYOUTS_DIR", "WAR3PY_RELEASE")}
            sys.modules["ui"] = fake_ui_pkg
            sys.modules["ui.u14_imgui_bridge"] = fake_bridge
            try:
                loader_path = STUDIO_ROOT / "tools" / "templates" / "project_base" / "ui" / "u16_layout_loader.py"
                spec = importlib.util.spec_from_file_location("u16_layout_loader_rel_test", loader_path)
                assert spec is not None and spec.loader is not None
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)

                # 4a. P0: WAR3PY_ASSETS_DIR 前缀剥离（src/assets/ 与 assets/ 均命中解压根目录）
                extracted_assets = proj / "extracted_assets"
                (extracted_assets / "ui_skin_v2").mkdir(parents=True)
                (extracted_assets / "ui").mkdir(parents=True)
                p_skin = extracted_assets / "ui_skin_v2" / "panel.png"
                p_uimg = extracted_assets / "ui" / "banner.png"
                p_skin.write_bytes(b"png1")
                p_uimg.write_bytes(b"png2")
                _os.environ["WAR3PY_ASSETS_DIR"] = str(extracted_assets)
                self.assertEqual(Path(mod._resolve_asset("src/assets/ui_skin_v2/panel.png")), p_skin)
                self.assertEqual(Path(mod._resolve_asset("assets/ui/banner.png")), p_uimg)

                # 4b. P0: WAR3PY_UI_LAYOUTS_DIR 读取（模拟 src_assets.zip 解压的 __ui_layouts__）
                ext_layouts = extracted_assets / "__ui_layouts__"
                ext_layouts.mkdir(parents=True)
                save_layout_file(ext_layouts / "hud_rel.ui.json", create_template_doc("hud_top_bar", "hud_rel"))
                _os.environ["WAR3PY_UI_LAYOUTS_DIR"] = str(ext_layouts)
                v_rel = mod.load_ui_layout("hud_rel", visible=False)
                self.assertEqual(v_rel.layout_id, "hud_rel")
                v_rel.destroy()

                # 4c. P0: importlib.resources 回退读取（模拟 scripts.dll 内存包，无磁盘目录）
                _os.environ.pop("WAR3PY_UI_LAYOUTS_DIR", None)
                sys.path.insert(0, str(stage))
                try:
                    mod._SRC_ROOT = proj / "nonexistent_src"
                    mod._PROJECT_ROOT = proj / "nonexistent_proj"
                    v_res = mod.load_ui_layout("shop", visible=False)
                    self.assertEqual(v_res.layout_id, "shop")
                    v_res.destroy()
                    suite_res = mod.load_all_ui_layouts(auto_watch=False)
                    self.assertIn("shop", suite_res.layout_ids)
                    suite_res.destroy_all()
                finally:
                    if str(stage) in sys.path:
                        sys.path.remove(str(stage))

                # 4d. P1: 15679 ui_live_update 命中现存真实窗口时原地移动/换肤与隐藏，不叠 uil_live_* 重影
                dummy.set_window("ig_shop", {
                    "title": "圣域商店", "x": 100, "y": 100, "w": 500, "h": 300, "visible": True,
                    "widgets": [{"type": "text", "text": "真实业务内容"}],
                })
                edited_doc = {"id": "shop_live", "widgets": [create_default_widget("panel", "ig_shop", x=360, y=220, w=720, h=460)]}
                hit_n = mod.apply_live_preview("shop_live", edited_doc)
                self.assertEqual(hit_n, 1)
                self.assertEqual(list(dummy._windows.keys()), ["ig_shop"])  # 绝不生成 uil_live_* 重影！
                self.assertEqual((dummy._windows["ig_shop"]["x"], dummy._windows["ig_shop"]["y"]), (360.0, 220.0))
                self.assertEqual(dummy._windows["ig_shop"]["widgets"][0]["text"], "真实业务内容")
                # 隐藏 ig_shop 面板 -> 真实窗口 visible 同步置为 False
                edited_doc["widgets"][0]["visible"] = False
                self.assertEqual(mod.apply_live_preview("shop_live", edited_doc), 1)
                self.assertFalse(dummy._windows["ig_shop"]["visible"])
                edited_doc["widgets"][0]["visible"] = True
                self.assertEqual(mod.apply_live_preview("shop_live", edited_doc), 1)
                self.assertTrue(dummy._windows["ig_shop"]["visible"])

                # 4e. P1: bind_window_layout + 磁盘热重载原地生效
                reloaded_events: list[str] = []
                layout_f = src / "ui_layouts" / "shop.ui.json"
                mod.bind_window_layout("ig_shop", layout_f, panel_id="ig_shop", on_reload=lambda d: reloaded_events.append(d["id"]), auto_watch=False)
                spec_over = mod.apply_layout_override("ig_shop", {"x": 0, "y": 0, "w": 100, "h": 100, "widgets": [{"type": "text", "text": "业务"}]})
                self.assertEqual((spec_over["x"], spec_over["y"]), (120.0, 90.0))
                self.assertEqual(spec_over["widgets"][0]["text"], "业务")
                # 修改磁盘上的 shop.ui.json 坐标 -> _poll_bound_layouts 自动原地移动 ig_shop 并触发回调
                disk_d = json.loads(layout_f.read_text(encoding="utf-8"))
                disk_d["widgets"][0]["x"] = 444.0
                layout_f.write_text(json.dumps(disk_d, ensure_ascii=False), encoding="utf-8")
                st = layout_f.stat()
                _os.utime(layout_f, ns=(st.st_atime_ns, st.st_mtime_ns + 20_000_000))
                self.assertEqual(mod._poll_bound_layouts(), 1)
                self.assertEqual(dummy._windows["ig_shop"]["x"], 444.0)
                self.assertEqual(reloaded_events, ["shop"])
                mod.unbind_window_layout("ig_shop")
            finally:
                for k, old in saved_mods.items():
                    if old is not None:
                        sys.modules[k] = old
                    else:
                        sys.modules.pop(k, None)
                for k, oldv in saved_env.items():
                    if oldv is not None:
                        _os.environ[k] = oldv
                    else:
                        _os.environ.pop(k, None)

    def test_ui_designer_popup_contrast_panning_and_multiselect(self) -> None:
        """回归验证：浅色主题下拉弹窗不黑底、画布鼠标中键平滑平移、以及框选多选批量改属性与父子同拖防重移。"""
        import re as _re
        from PySide6.QtCore import QEvent, QPointF, Qt
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtWidgets import QApplication, QComboBox, QDoubleSpinBox, QLabel
        from war3py_studio.qt_ui.theme import QT_THEMES, build_qss
        from war3py_studio.qt_ui.ui_designer_page import QtUIDesignerPage
        from war3py_studio.ui_designer.schema import create_default_widget

        app = QApplication.instance() or QApplication([])

        # 1. 静态 + QSS 规则检查：禁止容器未限定 setStyleSheet("background: transparent;")，且全局样式表显式给下拉弹窗不透明底色
        qt_ui_dir = Path(__file__).resolve().parents[1] / "war3py_studio" / "qt_ui"
        for pyf in qt_ui_dir.glob("*.py"):
            src = pyf.read_text(encoding="utf-8")
            self.assertIsNone(
                _re.search(r'\.setStyleSheet\(\s*["\']background:\s*transparent;\s*["\']\s*\)', src),
                f"{pyf.name} 存在未限定选择器的 background: transparent;，会级联污染子下拉框弹窗",
            )
        for tk in QT_THEMES:
            qss = build_qss(tk, show_bg=True)
            self.assertNotIn("QAbstractScrollArea::viewport", qss)
            self.assertIn("QComboBoxPrivateContainer", qss)
            self.assertIn("QComboBox QAbstractItemView::viewport", qss)
            self.assertIn("QWidget#TransparentHost", qss)

        # 2. 浅色主题下真实渲染 QComboBox 下拉列表，抽样像素必须为浅色而非黑底 (#000000)
        old_qss = app.styleSheet()
        app.setStyleSheet(build_qss("blue", show_bg=True))
        page = QtUIDesignerPage()
        try:
            page.resize(1280, 760)
            page._doc = {
                "id": "multi_test",
                "name": "多选与平移测试",
                "widgets": [
                    create_default_widget("panel", "p_bag", x=100, y=100, w=480, h=300),
                    create_default_widget("panel", "p_skill", x=660, y=100, w=480, h=300),
                    create_default_widget("icon_slot", "slot_1", x=20, y=50, w=48, h=48, parent_id="p_bag"),
                    create_default_widget("icon_slot", "slot_2", x=80, y=50, w=48, h=48, parent_id="p_bag"),
                    create_default_widget("icon_slot", "slot_3", x=140, y=50, w=48, h=48, parent_id="p_bag"),
                    create_default_widget("text", "lbl_1", x=20, y=120, w=160, h=28, parent_id="p_bag"),
                ],
            }
            page._selected_id = "slot_1"
            page._rebuild_scene_and_tree()
            page.show()
            app.processEvents()

            combos = page.insp_host.findChildren(QComboBox)
            self.assertGreaterEqual(len(combos), 2)
            cb0 = combos[0]
            # 校验 3 套浅色主题与 2 套深色主题的下拉弹窗实渲染背景色（浅色纯亮、深色卡片底而非纯黑透明穿透）
            for tk, tmeta in QT_THEMES.items():
                app.setStyleSheet(build_qss(tk, show_bg=True))
                app.processEvents()
                cb0.showPopup()
                app.processEvents()
                view = cb0.view()
                img = view.grab().toImage()
                px = img.pixelColor(max(2, img.width() - 16), 8)
                cb0.hidePopup()
                rgb_sum = px.red() + px.green() + px.blue()
                if tmeta["is_dark"] == "0":
                    self.assertGreater(
                        rgb_sum,
                        650,
                        f"浅色主题 {tk} 下拉框弹窗背景不应发黑，实际 RGB=({px.red()},{px.green()},{px.blue()})",
                    )
                else:
                    self.assertGreater(
                        rgb_sum,
                        40,
                        f"深色主题 {tk} 下拉框弹窗不应穿透成纯黑 #000000，实际 RGB=({px.red()},{px.green()},{px.blue()})",
                    )
            app.setStyleSheet(build_qss("blue", show_bg=True))
            app.processEvents()

            # 3. 滚轮光标锚定缩放（零漂移）+ 鼠标中键平移（小数步长精确 + 拖动中误触滚轮绝不弹回）
            from PySide6.QtCore import QPoint
            from PySide6.QtGui import QWheelEvent

            page.canvas_view.fit_canvas()
            app.processEvents()
            hbar = page.canvas_view.horizontalScrollBar()
            vbar = page.canvas_view.verticalScrollBar()
            self.assertGreater(hbar.maximum() - hbar.minimum(), 200)
            self.assertGreater(vbar.maximum() - vbar.minimum(), 200)

            # 3a. 偏离中心的滚轮缩放必须紧锁光标下场景坐标（旧代码 resetTransform 会漂移 70px）
            vp_pt = QPointF(120.0, 120.0)
            before_sp = page.canvas_view.mapToScene(vp_pt.toPoint())
            we_zoom = QWheelEvent(
                vp_pt,
                vp_pt,
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            page.canvas_view.wheelEvent(we_zoom)
            after_sp = page.canvas_view.mapToScene(vp_pt.toPoint())
            self.assertLess(abs(after_sp.x() - before_sp.x()), 4.0)
            self.assertLess(abs(after_sp.y() - before_sp.y()), 4.0)

            h0, v0 = hbar.value(), vbar.value()
            z0 = page.canvas_view._zoom

            p_start = QPointF(300.0, 240.0)
            ev_down = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                p_start,
                p_start,
                Qt.MouseButton.MiddleButton,
                Qt.MouseButton.MiddleButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mousePressEvent(ev_down)
            self.assertTrue(page.canvas_view._panning)

            # 3b. 按住中键平移期间误触物理滚轮刻度 -> 应被忽略，既不缩放也不破坏平移基准
            we_accidental = QWheelEvent(
                p_start,
                p_start,
                QPoint(0, 0),
                QPoint(0, 120),
                Qt.MouseButton.MiddleButton,
                Qt.KeyboardModifier.NoModifier,
                Qt.ScrollPhase.NoScrollPhase,
                False,
            )
            page.canvas_view.wheelEvent(we_accidental)
            self.assertAlmostEqual(page.canvas_view._zoom, z0, places=5)
            self.assertEqual((hbar.value(), vbar.value()), (h0, v0))

            # 连续 20 次 -0.6px 微移（旧代码 int(val - (-0.6)) 会永远截断为 0 纹丝不动）
            cur = QPointF(p_start)
            for _ in range(20):
                cur = QPointF(cur.x() - 0.6, cur.y() - 0.6)
                ev_mv = QMouseEvent(
                    QEvent.Type.MouseMove,
                    cur,
                    cur,
                    Qt.MouseButton.NoButton,
                    Qt.MouseButton.MiddleButton,
                    Qt.KeyboardModifier.NoModifier,
                )
                page.canvas_view.mouseMoveEvent(ev_mv)
            self.assertEqual(hbar.value(), h0 + 12)
            self.assertEqual(vbar.value(), v0 + 12)

            # 再向右下方拖动 100px
            cur2 = QPointF(p_start.x() + 100.0, p_start.y() + 80.0)
            ev_mv2 = QMouseEvent(
                QEvent.Type.MouseMove,
                cur2,
                cur2,
                Qt.MouseButton.NoButton,
                Qt.MouseButton.MiddleButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mouseMoveEvent(ev_mv2)
            self.assertEqual(hbar.value(), h0 - 100)
            self.assertEqual(vbar.value(), v0 - 80)

            ev_up = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                cur2,
                cur2,
                Qt.MouseButton.MiddleButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mouseReleaseEvent(ev_up)
            self.assertFalse(page.canvas_view._panning)

            # 4. 框选同类型多选：批量改宽、批量改色、批量改父容器、批量偏移，且多选状态在刷新后保持不丢失
            page.scene.clearSelection()
            for sid in ("slot_1", "slot_2", "slot_3"):
                page._items_by_id[sid].setSelected(True)
            app.processEvents()
            self.assertEqual(set(page._selected_ids), {"slot_1", "slot_2", "slot_3"})
            hdr_texts = [lb.text() for lb in page.insp_host.findChildren(QLabel)]
            self.assertTrue(any("批量编辑 · 3 个图标槽位" in t for t in hdr_texts), f"未显示批量编辑标题: {hdr_texts[:4]}")

            # 批量改宽度 -> 3 个槽位全部生效
            spins = page.insp_host.findChildren(QDoubleSpinBox)
            # 几何区前 4 个 spin 为 X, Y, 宽, 高
            spins[2].setValue(64.0)
            self.assertEqual({page._find_node(sid)["w"] for sid in ("slot_1", "slot_2", "slot_3")}, {64.0})

            # 批量改边框色 -> 3 个槽位全部生效
            page._edit_nodes_prop(["slot_1", "slot_2", "slot_3"], "border_color", "#38BDF8")
            self.assertEqual({page._find_node(sid)["props"]["border_color"] for sid in ("slot_1", "slot_2", "slot_3")}, {"#38BDF8"})

            # 批量切换父容器 -> 3 个槽位全部迁移到 p_skill，且多选仍完整保持 3 项！
            page._reparent_nodes(["slot_1", "slot_2", "slot_3"], "p_skill")
            self.assertEqual({page._find_node(sid)["parent"] for sid in ("slot_1", "slot_2", "slot_3")}, {"p_skill"})
            self.assertEqual(set(page._get_selected_ids()), {"slot_1", "slot_2", "slot_3"})

            # 批量整体偏移 -> 3 个槽位同时偏移且保持多选
            old_xs = {sid: page._find_node(sid)["x"] for sid in ("slot_1", "slot_2", "slot_3")}
            self.assertTrue(page._nudge_nodes(["slot_1", "slot_2", "slot_3"], 12.0, -4.0))
            for sid in ("slot_1", "slot_2", "slot_3"):
                self.assertAlmostEqual(page._find_node(sid)["x"], old_xs[sid] + 12.0, places=1)
            self.assertEqual(set(page._get_selected_ids()), {"slot_1", "slot_2", "slot_3"})

            # 5. 框选混合类型（面板 + 槽位 + 文本）：批量改显隐 + 同步父子拖动不产生 2 倍位移
            page.scene.clearSelection()
            for sid in ("p_skill", "slot_1", "lbl_1"):
                page._items_by_id[sid].setSelected(True)
            app.processEvents()
            hdr_mixed = [lb.text() for lb in page.insp_host.findChildren(QLabel)]
            self.assertTrue(any("批量编辑 · 3 个混合控件" in t for t in hdr_mixed), f"混合多选标题异常: {hdr_mixed[:4]}")

            rel_before = (page._find_node("slot_1")["x"], page._find_node("slot_1")["y"])
            # 模拟父子同时被框选后整体偏移 -> 子控件相对坐标不得重复累加
            p_before = (page._find_node("p_skill")["x"], page._find_node("p_skill")["y"])
            page._nudge_nodes(["p_skill", "slot_1"], 30.0, 20.0)
            self.assertAlmostEqual(page._find_node("p_skill")["x"], p_before[0] + 30.0, places=1)
            self.assertAlmostEqual(page._find_node("p_skill")["y"], p_before[1] + 20.0, places=1)
            self.assertEqual((page._find_node("slot_1")["x"], page._find_node("slot_1")["y"]), rel_before)

            # 模拟父子同选时的几何回调（拖动子项时因祖先也在选中集中，不应把相对坐标改歪）
            page._on_item_geometry_changed("slot_1", 999.0, 999.0, page._find_node("slot_1")["w"], page._find_node("slot_1")["h"])
            self.assertEqual((page._find_node("slot_1")["x"], page._find_node("slot_1")["y"]), rel_before)

            # 6. 层级大纲拖拽管理任意控件父子级关系、Z 序调序、防环、保坐标、级联显隐与 ImGui 编译
            from war3py_studio.ui_designer.schema import (
                compile_layout_to_imgui_windows,
                compute_all_abs_rects,
                normalize_layout_doc,
            )

            page._doc = {
                "id": "arb_parent_test",
                "name": "任意父子级嵌套测试",
                "widgets": [
                    create_default_widget("image", "img_bg", x=200, y=150, w=320, h=180),
                    create_default_widget("icon_slot", "slot_a", x=240, y=190, w=56, h=56),
                    create_default_widget("text", "lbl_badge", x=250, y=200, w=80, h=24),
                    create_default_widget("button", "btn_1", x=600, y=200, w=120, h=36),
                    create_default_widget("button", "btn_2", x=600, y=260, w=120, h=36),
                ],
            }
            page._selected_id = "slot_a"
            page._rebuild_scene_and_tree()

            # 属性面板「父容器」下拉应包含非 panel 控件（如 img_bg / btn_1），并排除自身 slot_a
            p_combo = page.insp_host.findChildren(QComboBox)[0]
            p_datas = {p_combo.itemData(i) for i in range(p_combo.count())}
            self.assertIn("img_bg", p_datas)
            self.assertIn("btn_1", p_datas)
            self.assertNotIn("slot_a", p_datas)

            # 拖拽 slot_a 到 img_bg 内部 -> 任意控件建立父子级且屏幕绝对坐标保持不变 (240, 190) -> 相对 (40, 40)
            self.assertTrue(page._on_tree_hierarchy_dropped(["slot_a"], "img_bg", "on"))
            self.assertEqual(page._find_node("slot_a")["parent"], "img_bg")
            self.assertAlmostEqual(page._find_node("slot_a")["x"], 40.0, places=1)
            self.assertAlmostEqual(page._find_node("slot_a")["y"], 40.0, places=1)

            # 再拖拽 lbl_badge 到 slot_a 内部 -> 形成 3 层非容器链 img_bg -> slot_a -> lbl_badge
            self.assertTrue(page._on_tree_hierarchy_dropped(["lbl_badge"], "slot_a", "on"))
            self.assertEqual(page._find_node("lbl_badge")["parent"], "slot_a")
            self.assertAlmostEqual(page._find_node("lbl_badge")["x"], 10.0, places=1)
            self.assertAlmostEqual(page._find_node("lbl_badge")["y"], 10.0, places=1)

            # 协议归一化与绝对坐标计算必须完整保留 3 层任意嵌套
            norm_arb = normalize_layout_doc(page._doc)
            norm_by_id = {w["id"]: w for w in norm_arb["widgets"]}
            self.assertEqual(norm_by_id["slot_a"]["parent"], "img_bg")
            self.assertEqual(norm_by_id["lbl_badge"]["parent"], "slot_a")
            abs_arb = compute_all_abs_rects(norm_arb["widgets"])
            self.assertEqual(abs_arb["lbl_badge"][:2], (250.0, 200.0))

            # ImGui 编译应按父在前、子在后顺序输出且 pos 精准对齐
            wins_arb = compile_layout_to_imgui_windows(page._doc)
            flat_ids = [w["id"] for _, sp in wins_arb for w in sp.get("widgets", [])]
            self.assertIn("img_bg", flat_ids)
            self.assertIn("slot_a", flat_ids)
            self.assertIn("lbl_badge", flat_ids)
            self.assertLess(flat_ids.index("img_bg"), flat_ids.index("slot_a"))
            self.assertLess(flat_ids.index("slot_a"), flat_ids.index("lbl_badge"))

            # 级联显隐：隐藏顶层 img_bg，画布和编译结果中 slot_a / lbl_badge 均同步隐藏
            page._edit_node_field("img_bg", "visible", False)
            self.assertFalse(page._items_by_id["img_bg"].isVisible())
            self.assertFalse(page._items_by_id["slot_a"].isVisible())
            self.assertFalse(page._items_by_id["lbl_badge"].isVisible())
            wins_hidden = compile_layout_to_imgui_windows(page._doc)
            flat_hidden = [w["id"] for _, sp in wins_hidden for w in sp.get("widgets", [])]
            self.assertNotIn("img_bg", flat_hidden)
            self.assertNotIn("slot_a", flat_hidden)
            self.assertNotIn("lbl_badge", flat_hidden)
            page._edit_node_field("img_bg", "visible", True)

            # 防环校验：试图把 img_bg 拖到其孙节点 lbl_badge 内部必须被拒绝
            self.assertFalse(page._on_tree_hierarchy_dropped(["img_bg"], "lbl_badge", "on"))
            self.assertEqual(page._find_node("img_bg")["parent"], "")

            # 同级拖拽排序：拖 btn_1 到 btn_2 上方(above) -> btn_1 的 Z 序严格高于 btn_2；拖到下方(below) -> Z 序低于 btn_2
            self.assertTrue(page._on_tree_hierarchy_dropped(["btn_1"], "btn_2", "above"))
            self.assertGreater(page._items_by_id["btn_1"].zValue(), page._items_by_id["btn_2"].zValue())
            self.assertTrue(page._on_tree_hierarchy_dropped(["btn_1"], "btn_2", "below"))
            self.assertLess(page._items_by_id["btn_1"].zValue(), page._items_by_id["btn_2"].zValue())

            # 拖到空白区(root)：将 slot_a（连带子节点 lbl_badge）升回顶层画布且屏幕坐标不变
            self.assertTrue(page._on_tree_hierarchy_dropped(["slot_a"], "", "root"))
            self.assertEqual(page._find_node("slot_a")["parent"], "")
            self.assertEqual(page._find_node("lbl_badge")["parent"], "slot_a")
            abs_after_root = compute_all_abs_rects(page._doc["widgets"])
            self.assertEqual(abs_after_root["slot_a"][:2], (240.0, 190.0))
            self.assertEqual(abs_after_root["lbl_badge"][:2], (250.0, 200.0))

            # 7. 文本对齐（水平左/中/右 + 垂直上/中/下）：检查器配置 + 局内编译偏移折算
            t_doc = {
                "id": "text_align_test",
                "widgets": [
                    create_default_widget("panel", "p_txt", x=100, y=100, w=400, h=200),
                    create_default_widget("text", "t_center", x=20, y=40, w=300, h=80, parent_id="p_txt"),
                ],
            }
            t_doc["widgets"][1]["props"].update({"text": "居中文本", "align": "center", "valign": "center"})
            wins_t = compile_layout_to_imgui_windows(t_doc)
            tw_spec = wins_t[0][1]["widgets"][0]
            self.assertEqual(tw_spec["align"], "center")
            self.assertEqual(tw_spec["valign"], "center")
            # 居中后 pos 应相对 (20, 40) 向右下方偏移，兼容原生 war3_imgui.dll
            self.assertGreater(tw_spec["pos"][0], 20.0)
            self.assertGreater(tw_spec["pos"][1], 40.0)

            # 右对齐 pos[0] 应大于居中 pos[0]
            t_doc["widgets"][1]["props"]["align"] = "right"
            t_doc["widgets"][1]["props"]["valign"] = "bottom"
            tw_right = compile_layout_to_imgui_windows(t_doc)[0][1]["widgets"][0]
            self.assertGreater(tw_right["pos"][0], tw_spec["pos"][0])
            self.assertGreater(tw_right["pos"][1], tw_spec["pos"][1])

            # 8. 文本字号（setPixelSize + 防 28px 默认框高裁切）：调整字号后画布渲染像素面积严格递增且 font_scale 同步更新
            from PySide6.QtWidgets import QSpinBox

            page._doc = {
                "id": "font_size_test",
                "widgets": [
                    create_default_widget("panel", "p_fs", x=100, y=100, w=360, h=120),
                    create_default_widget("text", "t_fs", x=16, y=16, w=280, h=28, parent_id="p_fs"),
                ],
            }
            page._selected_id = "t_fs"
            page._rebuild_scene_and_tree()
            page.canvas_view.set_zoom(1.0)
            page.canvas_view.centerOn(240, 160)
            app.processEvents()
            it_fs = page._items_by_id["t_fs"]
            fs_spin = page.insp_host.findChildren(QSpinBox)[0]

            def _bright_px_for_fs(val: int) -> int:
                fs_spin.setValue(val)
                app.processEvents()
                vr = page.canvas_view.mapFromScene(it_fs.sceneBoundingRect().adjusted(0, 0, 0, 40)).boundingRect()
                im = page.canvas_view.viewport().grab(vr).toImage()
                return sum(
                    1
                    for yy in range(im.height())
                    for xx in range(im.width())
                    if im.pixelColor(xx, yy).red() > 180 and im.pixelColor(xx, yy).green() > 180
                )

            px_10 = _bright_px_for_fs(10)
            px_24 = _bright_px_for_fs(24)
            px_44 = _bright_px_for_fs(44)
            self.assertLess(px_10, px_24, f"字号从 10 调到 24 后画布文字面积应明显增大: {px_10} vs {px_24}")
            self.assertLess(px_24, px_44, f"字号从 24 调到 44 后画布文字面积应明显增大: {px_24} vs {px_44}")
            self.assertAlmostEqual(
                compile_layout_to_imgui_windows(page._doc)[0][1]["widgets"][0]["font_scale"],
                round(44 / 17.0, 2),
                places=2,
            )

            # 9. 带尾随回车的矮文本框（56x16, 13px, 水平/垂直居中）绝不能被空行顶到选框上沿
            from PySide6.QtCore import QRectF

            page._doc = {
                "id": "trailing_nl_center_test",
                "widgets": [
                    create_default_widget("panel", "p_nl", x=100, y=100, w=200, h=100),
                    create_default_widget("text", "t_nl", x=48, y=18, w=56, h=16, parent_id="p_nl"),
                ],
            }
            page._doc["widgets"][1]["props"].update(
                {"text": "199999\n", "font_size": 13, "align": "center", "valign": "center", "wrap": True}
            )
            page._selected_id = ""
            page._rebuild_scene_and_tree()
            page.canvas_view.set_zoom(2.0)
            page.canvas_view.centerOn(176, 126)
            app.processEvents()
            it_nl = page._items_by_id["t_nl"]
            vr_nl = page.canvas_view.mapFromScene(it_nl.sceneBoundingRect().adjusted(0, -12, 0, 12)).boundingRect()
            box_vr = page.canvas_view.mapFromScene(
                it_nl.mapToScene(QRectF(0.0, 0.0, 56.0, 16.0)).boundingRect()
            ).boundingRect()
            im_nl = page.canvas_view.viewport().grab(vr_nl).toImage()
            ys_lit = [
                yy
                for yy in range(im_nl.height())
                if any(im_nl.pixelColor(xx, yy).red() > 180 and im_nl.pixelColor(xx, yy).green() > 180 for xx in range(im_nl.width()))
            ]
            self.assertTrue(ys_lit, "应能渲染出 199999 文本像素")
            text_mid_y = (min(ys_lit) + max(ys_lit)) / 2.0
            box_mid_y = (box_vr.top() + box_vr.bottom()) / 2.0 - vr_nl.top()
            self.assertLess(abs(text_mid_y - box_mid_y), 4.0, f"垂直居中偏离过大: text_mid={text_mid_y}, box_mid={box_mid_y}")

            # 10. 多选两个字号不同的文本（13 vs 28），通过 editingFinished 或快捷字号按钮统一设为 13 必须两项全部生效
            page._doc = {
                "id": "multi_fs_test",
                "widgets": [
                    create_default_widget("text", "tm_1", x=100, y=100, w=120, h=28),
                    create_default_widget("text", "tm_2", x=100, y=140, w=120, h=28),
                ],
            }
            page._doc["widgets"][0]["props"]["font_size"] = 13
            page._doc["widgets"][1]["props"]["font_size"] = 28
            page._rebuild_scene_and_tree()
            page.scene.clearSelection()
            page._items_by_id["tm_1"].setSelected(True)
            page._items_by_id["tm_2"].setSelected(True)
            app.processEvents()
            sp_mfs = page.insp_host.findChildren(QSpinBox)[0]
            # 此时 sp_mfs.value() 等于首选中项的字号，直接触发 editingFinished 也必须把两项统一到该值
            expected_fs = sp_mfs.value()
            sp_mfs.editingFinished.emit()
            self.assertEqual(page._find_node("tm_1")["props"]["font_size"], expected_fs)
            self.assertEqual(page._find_node("tm_2")["props"]["font_size"], expected_fs)

            # 11. 层级大纲折叠状态在重建刷新及重新加载文件后均应持久保持
            import tempfile as _tf
            from war3py_studio.ui_designer.schema import save_layout_file

            with _tf.TemporaryDirectory() as td:
                td_p = Path(td)
                state_f = td_p / "ui_tree_state.json"
                layout_f = td_p / "collapse_demo.ui.json"
                page._get_tree_state_file = lambda: state_f  # type: ignore[method-assign]
                save_layout_file(
                    layout_f,
                    {
                        "id": "collapse_demo",
                        "widgets": [
                            create_default_widget("panel", "p_a", x=40, y=40, w=200, h=120),
                            create_default_widget("icon_slot", "c_a1", x=10, y=10, w=48, h=48, parent_id="p_a"),
                            create_default_widget("panel", "p_b", x=300, y=40, w=200, h=120),
                            create_default_widget("icon_slot", "c_b1", x=10, y=10, w=48, h=48, parent_id="p_b"),
                        ],
                    },
                )
                page._load_file(layout_f)
                app.processEvents()

                def _find_ti(wid: str):
                    for ii in range(page.tree.topLevelItemCount()):
                        it_t = page.tree.topLevelItem(ii)
                        if it_t.data(0, Qt.ItemDataRole.UserRole) == wid:
                            return it_t
                    return None

                ti_a = _find_ti("p_a")
                ti_b = _find_ti("p_b")
                self.assertIsNotNone(ti_a)
                self.assertTrue(ti_a.isExpanded())
                # 折叠 p_a
                ti_a.setExpanded(False)
                app.processEvents()
                self.assertIn("p_a", page._collapsed_ids)
                self.assertTrue(state_f.is_file())
                # 触发编辑重建（如修改 p_b 坐标）后，p_a 必须依然保持折叠态！
                page._edit_node_field("p_b", "x", 320.0)
                app.processEvents()
                self.assertFalse(_find_ti("p_a").isExpanded())
                self.assertTrue(_find_ti("p_b").isExpanded())
                # 重新加载该布局文件（模拟切换布局/重启），p_a 依然自动恢复为折叠态！
                page._collapsed_ids.clear()
                page._load_file(layout_f)
                app.processEvents()
                self.assertFalse(_find_ti("p_a").isExpanded())
                self.assertTrue(_find_ti("p_b").isExpanded())
                # 一键全部折叠 / 全部展开
                page._collapse_all_tree_items()
                self.assertEqual(page._collapsed_ids, {"p_a", "p_b"})
                self.assertFalse(_find_ti("p_b").isExpanded())
                page._expand_all_tree_items()
                self.assertEqual(page._collapsed_ids, set())
                self.assertTrue(_find_ti("p_a").isExpanded())

            # 12. 左右属性行（stat_row）支持左右独立调节字号，并在局内编译时按各自 font_scale 精准输出
            page._doc = {
                "id": "stat_row_fs_test",
                "widgets": [
                    create_default_widget("panel", "p_sr", x=100, y=100, w=320, h=120),
                    create_default_widget("stat_row", "sr_1", x=16, y=20, w=260, h=32, parent_id="p_sr"),
                ],
            }
            page._selected_id = "sr_1"
            page._rebuild_scene_and_tree()
            app.processEvents()
            sr_spins = page.insp_host.findChildren(QSpinBox)
            self.assertGreaterEqual(len(sr_spins), 2, "stat_row 应提供左右两个独立字号旋钮")
            sr_spins[0].setValue(13)
            sr_spins[1].setValue(24)
            self.assertEqual(page._find_node("sr_1")["props"]["left_font_size"], 13)
            self.assertEqual(page._find_node("sr_1")["props"]["right_font_size"], 24)
            sr_compiled = compile_layout_to_imgui_windows(page._doc)[0][1]["widgets"]
            self.assertEqual(len(sr_compiled), 2)
            self.assertAlmostEqual(sr_compiled[0]["font_scale"], round(13 / 17.0, 2), places=2)
            self.assertAlmostEqual(sr_compiled[1]["font_scale"], round(24 / 17.0, 2), places=2)
            self.assertGreater(sr_compiled[1]["pos"][0], sr_compiled[0]["pos"][0])

            # 13. 缩放手柄可靠性：紧贴 shape() 不抢邻近点击、低倍率(0.4x)大容差、被高 Z 子控件覆盖时依然点中父面板手柄，且左边界不滑走
            from PySide6.QtCore import QEvent, QPointF, QRectF
            from PySide6.QtGui import QMouseEvent

            page._doc = {
                "id": "handle_hit_test",
                "widgets": [
                    create_default_widget("panel", "p_parent", x=100, y=100, w=200, h=120),
                    # 子控件紧贴父面板右下角且 Z 序更高
                    create_default_widget("button", "b_cover", x=140, y=80, w=60, h=40, parent_id="p_parent"),
                    # 仅隔 6px 的相邻控件（此前 20px boundingRect 隐形光环会直接偷走手柄点击）
                    create_default_widget("button", "b_neighbor", x=306, y=100, w=80, h=120),
                ],
            }
            page._selected_id = "p_parent"
            page._selected_ids = ["p_parent"]
            page._grid_snap_step = 1
            page._rebuild_scene_and_tree()
            page.canvas_view.set_zoom(0.40)
            app.processEvents()

            p_item = page._items_by_id["p_parent"]
            n_item = page._items_by_id["b_neighbor"]
            # 验证未选中相邻控件的 shape() 严格等于自身矩形，不含 20px 外扩光环
            self.assertEqual(n_item.shape().boundingRect(), QRectF(0.0, 0.0, 80.0, 120.0))
            # 验证 0.40x 低倍率下点击被子控件盖住的父面板右下角（略偏外 4 场景像素），顶层视口优先命中 p_parent 的 br 手柄！
            target_it, hit_h = page.canvas_view._hit_selected_handle(QPointF(304.0, 222.0))
            self.assertIs(target_it, p_item)
            self.assertEqual(hit_h, "br")

            # 模拟从视图发起鼠标左键拖拽父面板 br 手柄扩大 40x30
            vp_start = page.canvas_view.mapFromScene(QPointF(300.0, 220.0))
            vp_end = page.canvas_view.mapFromScene(QPointF(340.0, 250.0))
            ev_down = QMouseEvent(
                QEvent.Type.MouseButtonPress,
                QPointF(vp_start),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mousePressEvent(ev_down)
            self.assertIs(page.canvas_view._resizing_item, p_item)
            ev_move = QMouseEvent(
                QEvent.Type.MouseMove,
                QPointF(vp_end),
                Qt.MouseButton.NoButton,
                Qt.MouseButton.LeftButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mouseMoveEvent(ev_move)
            ev_up = QMouseEvent(
                QEvent.Type.MouseButtonRelease,
                QPointF(vp_end),
                Qt.MouseButton.LeftButton,
                Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier,
            )
            page.canvas_view.mouseReleaseEvent(ev_up)
            self.assertIsNone(page.canvas_view._resizing_item)
            self.assertAlmostEqual(p_item._w, 240.0, delta=3.0)
            self.assertAlmostEqual(p_item._h, 150.0, delta=3.0)

            # 验证拖左边界超过右边界时，x 锚定在 right - 16 不滑走
            p_item.begin_handle_resize("l", QPointF(100.0, 160.0))
            p_item.update_handle_resize(QPointF(600.0, 160.0))
            p_item.end_handle_resize()
            self.assertAlmostEqual(p_item._w, 16.0, delta=1.0)
            self.assertAlmostEqual(p_item.pos().x(), 100.0 + 240.0 - 16.0, delta=3.5)
        finally:
            page.close()
            app.setStyleSheet(old_qss)

    def test_external_model_and_ui_asset_hot_reload(self) -> None:
        """回归验证：外部修改模型(.mdx/.blp)与 UI 贴图(.png/.blp)时，地形页与 UI 设计器均实时热重载缓存且不丢未保存编辑。"""
        import os
        import time
        from PIL import Image
        from PySide6.QtWidgets import QApplication
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui import terrain_page as tp
        from war3py_studio.qt_ui.ui_designer_page import QtUIDesignerPage
        from war3py_studio.ui_designer.schema import create_default_widget, save_layout_file

        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory(prefix="hot_asset_reload_") as td:
            proj = Path(td)
            map_dir = proj / "dist" / "maps" / "demo" / "map"
            map_dir.mkdir(parents=True, exist_ok=True)
            model_dir = proj / "assets" / "models"
            model_dir.mkdir(parents=True, exist_ok=True)
            hero_mdx = model_dir / "hero.mdx"
            hero_mdx.write_bytes(b"MDLX" + b"\x00" * 32)

            ui_dir = proj / "src" / "assets" / "ui"
            ui_dir.mkdir(parents=True, exist_ok=True)
            btn_png = ui_dir / "btn_ok.png"
            Image.new("RGBA", (16, 16), (255, 0, 0, 255)).save(btn_png)

            layouts_dir = proj / "src" / "ui_layouts"
            layouts_dir.mkdir(parents=True, exist_ok=True)
            doc = {
                "id": "hud_hot",
                "widgets": [
                    create_default_widget("panel", "p1", x=0, y=0, w=200, h=120),
                    create_default_widget("image", "img1", x=10, y=10, w=64, h=64, parent_id="p1"),
                ],
            }
            doc["widgets"][1]["props"]["path"] = "src/assets/ui/btn_ok.png"
            save_layout_file(layouts_dir / "hud_hot.ui.json", doc)

            cfg = StudioConfig(project_dir=str(proj), map_name="demo")

            # 1. 地形编辑器：外部修改嵌套子目录 models/hero.mdx -> 无损清理模型与 GL 纹理缓存，不触发冲突横幅
            PageCls = [v for k, v in vars(tp).items() if k.endswith("Page") and isinstance(v, type)][0]
            tpage = PageCls(lambda: cfg, lambda _l, _m: None)
            try:
                tpage.reload(force=True)
                tpage._asset_loader._tex_model_cache["models\\hero.mdx"] = None
                tpage.gl_view._mdx_tex_cache["models\\hero.mdx"] = None
                tpage.gl_view._unit_gl_tex_cache["models\\hero.blp"] = 0
                tpage._dirty = True

                hero_mdx.write_bytes(b"MDLX" + b"\x01" * 64)
                st = hero_mdx.stat()
                os.utime(hero_mdx, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))

                self.assertTrue(tpage._check_external_changes())
                self.assertEqual(tpage._asset_loader._tex_model_cache, {})
                self.assertEqual(tpage.gl_view._mdx_tex_cache, {})
                self.assertEqual(tpage.gl_view._unit_gl_tex_cache, {})
                self.assertTrue(tpage._dirty)
                self.assertFalse(tpage._external_conflict)
            finally:
                tpage.close()

            # 2. UI 设计器：外部覆盖 src/assets/ui/btn_ok.png (红 -> 绿) -> 实时清缓存重读绿色像素，不弹冲突横幅
            upage = QtUIDesignerPage(on_log=lambda _l, _m: None)
            try:
                upage.set_project(cfg)
                app.processEvents()
                pix1 = upage._tex_cache.get_pixmap("src/assets/ui/btn_ok.png")
                self.assertIsNotNone(pix1)
                c1 = pix1.toImage().pixelColor(8, 8)
                self.assertEqual((c1.red(), c1.green(), c1.blue()), (255, 0, 0))

                upage._set_dirty(True)
                Image.new("RGBA", (16, 16), (0, 255, 0, 255)).save(btn_png)
                st2 = btn_png.stat()
                os.utime(btn_png, ns=(st2.st_atime_ns, st2.st_mtime_ns + 2_000_000_000))

                self.assertTrue(upage._handle_external_change())
                self.assertFalse(upage.conflict_bar.isVisible())
                self.assertTrue(upage._dirty)
                pix2 = upage._tex_cache.get_pixmap("src/assets/ui/btn_ok.png")
                self.assertIsNotNone(pix2)
                c2 = pix2.toImage().pixelColor(8, 8)
                self.assertEqual((c2.red(), c2.green(), c2.blue()), (0, 255, 0))

                # 3. UI 设计器：外部修改叠层参考布局 ref_hud.ui.json -> 原地刷新参考底图，不弹冲突横幅
                ref_file = layouts_dir / "ref_hud.ui.json"
                ref_doc = {
                    "id": "ref_hud",
                    "widgets": [create_default_widget("panel", "rp1", x=0, y=0, w=120, h=60)],
                }
                save_layout_file(ref_file, ref_doc)
                upage._layout_snapshot = upage._scan_layout_snapshot()
                upage._toggle_ref_layout(ref_file, True)
                self.assertEqual(len(upage._ref_docs_cache), 1)
                self.assertEqual(upage._ref_docs_cache[0]["widgets"][0]["w"], 120)

                ref_doc["widgets"][0]["w"] = 360
                save_layout_file(ref_file, ref_doc)
                st_r = ref_file.stat()
                os.utime(ref_file, ns=(st_r.st_atime_ns, st_r.st_mtime_ns + 2_000_000_000))
                self.assertTrue(upage._handle_external_change(from_poll=True))
                self.assertFalse(upage.conflict_bar.isVisible())
                self.assertTrue(upage._dirty)
                self.assertEqual(upage._ref_docs_cache[0]["widgets"][0]["w"], 360)
            finally:
                upage.close()

            # 4. 代码结构管理器：外部新增/修改 src/gameplay/boss.py -> 自动重扫收录
            from war3py_studio.qt_ui.code_structure_page import QtCodeStructurePage

            (proj / "src" / "gameplay").mkdir(parents=True, exist_ok=True)
            (proj / "src" / "gameplay" / "init_a.py").write_text("def hello():\n    return 1\n", encoding="utf-8")
            cpage = QtCodeStructurePage(lambda: cfg, lambda _l, _m: None)
            try:
                cpage.reload(force=True)
                self.assertIn("src/gameplay/init_a.py", cpage._file_map)
                self.assertNotIn("src/gameplay/boss.py", cpage._file_map)

                boss_py = proj / "src" / "gameplay" / "boss.py"
                boss_py.write_text("class BossAI:\n    pass\n", encoding="utf-8")
                self.assertTrue(cpage._check_external_changes())
                self.assertIn("src/gameplay/boss.py", cpage._file_map)
            finally:
                cpage.close()

            # 5. 项目工作台：外部新增地图 w3x 与解包 war3map.w3e -> 自动更新地图下拉与状态灯
            from war3py_studio.qt_ui.workbench_page import QtWorkbenchPage

            wpage = QtWorkbenchPage(lambda: cfg, lambda: None)
            try:
                self.assertIn("未找到", wpage.lbl_lamp_map.text())
                (map_dir / "war3map.w3e").write_bytes(b"W3E!\x0b\x00\x00\x00")
                (proj / "dist" / "maps" / "arena2.w3x").write_bytes(b"HM3W")
                self.assertTrue(wpage._check_external_changes())
                self.assertIn("JSON 就绪", wpage.lbl_lamp_map.text())
                map_items = [wpage.cmb_map.itemText(i) for i in range(wpage.cmb_map.count())]
                self.assertIn("arena2", map_items)
            finally:
                wpage.close()

    def test_terrain_ai_bridge_ops_audit_mcp_and_snapshot(self) -> None:
        """端到端验收地形编辑器外部 AI 联动：端口冲突保护、实时 HTTP 桥接、19 类 AI 指令、审计、俯视截屏、Ctrl+Z 撤销、标准 MCP 与 CLI 解析。"""
        import json
        import threading
        import time
        from PIL import Image
        from PySide6.QtWidgets import QApplication
        from war3py_studio.cli import build_parser
        from war3py_studio.config import StudioConfig
        from war3py_studio.qt_ui.terrain_page import QtTerrainEditorPage
        from war3py_studio.terrain_editor.ai_bridge import (
            build_ai_prompt_guide,
            build_mcp_config_snippet,
            call_terrain_ai,
            handle_mcp_request,
        )
        from war3py_studio.terrain_editor.store import PlacedUnit, W3eMap, save_units_doo, save_w3e

        app = QApplication.instance() or QApplication([])

        def _call_while_pumping(fn):
            out = {}
            done = threading.Event()

            def _worker():
                try:
                    out["val"] = fn()
                except Exception as exc:
                    out["err"] = exc
                finally:
                    done.set()

            t = threading.Thread(target=_worker, daemon=True)
            t.start()
            t0 = time.monotonic()
            while not done.is_set():
                app.processEvents()
                time.sleep(0.005)
                if time.monotonic() - t0 > 20.0:
                    raise TimeoutError("Live AI bridge call timed out")
            t.join(timeout=1.0)
            if "err" in out:
                raise out["err"]
            return out["val"]

        gw, gh = 33, 33
        total = gw * gh
        w3e = W3eMap(
            version=11,
            tileset=b"L",
            custom_tileset=1,
            ground_tiles=["Ldrt", "Lgrs", "Lrok", "Ldrg"],
            cliff_tiles=["CLdi", "CDsq"],
            grid_w=gw,
            grid_h=gh,
            center_x=-2048.0,
            center_y=-2048.0,
            ground_heights=[8192] * total,
            water_raws=[0x2000] * total,
            flags_and_texs=[1] * total,
            details=[0] * total,
            cliff_and_layers=[2] * total,
        )
        init_units = [
            PlacedUnit(type_id="sloc", variation=0, x=-1200.0, y=0.0, z=0.0, angle_deg=0.0, player=0, creation_id=1),
            PlacedUnit(type_id="sloc", variation=0, x=1200.0, y=0.0, z=0.0, angle_deg=180.0, player=1, creation_id=2),
        ]

        with tempfile.TemporaryDirectory(prefix="terrain_ai_bridge_") as td:
            proj = Path(td)
            map_dir = proj / "dist" / "maps" / "ai_demo" / "map"
            map_dir.mkdir(parents=True, exist_ok=True)
            save_w3e(map_dir / "war3map.w3e", w3e, also_update_wpm=True)
            save_units_doo(map_dir / "war3mapUnits.doo", init_units)

            cfg = StudioConfig(
                project_dir=str(proj),
                tools_dir=str(STUDIO_ROOT / "tools"),
                map_name="ai_demo",
            )

            # 1. 实时 QtTerrainEditorPage + HTTP 桥接测试
            page = QtTerrainEditorPage(lambda: cfg, lambda _l, _m: None)
            try:
                page.reload(force=True)
                self.assertIsNotNone(page._w3e)

                # 端口冲突保护：不能绑定到 15679 (studio_bridge) 或 5678 (debugpy)
                ok_c1, msg_c1 = page.start_ai_bridge(15679)
                self.assertFalse(ok_c1)
                self.assertIn("冲突", msg_c1)
                ok_c2, _ = page.start_ai_bridge(5678)
                self.assertFalse(ok_c2)

                # 使用系统分配的空闲端口启动实时桥接
                ok_start, _ = page.start_ai_bridge(0)
                self.assertTrue(ok_start)
                live_port = page._ai_bridge.port
                self.assertGreater(live_port, 0)
                self.assertIn(str(live_port), page.btn_ai_bridge.text())

                # GET /health & /scene & /catalog
                h = _call_while_pumping(lambda: call_terrain_ai(cfg, "health", port=live_port))
                self.assertTrue(h["ok"])
                self.assertEqual(h["mode"], "live_gui")
                self.assertTrue(h["loaded"])

                sc = _call_while_pumping(lambda: call_terrain_ai(cfg, "scene", {"grid": 12}, port=live_port))
                self.assertTrue(sc["ok"])
                self.assertEqual(sc["mode"], "live_gui")
                self.assertEqual(sc["map_size"]["grid_w"], 33)
                self.assertEqual(len(sc["spawn_points"]), 2)

                cat = _call_while_pumping(lambda: call_terrain_ai(cfg, "catalog", {"kind": "doodad", "q": "树", "limit": 10}, port=live_port))
                self.assertTrue(cat["ok"])
                self.assertGreater(len(cat["items"]), 0)

                # POST /ops 一次执行多类 AI 地形/水体/悬崖/装饰物/单位/区域/通行/自动修路/镜像指令
                ops_batch = [
                    {"op": "generate_macro_terrain", "preset": "river_valley", "seed": 7, "river_width": 260},
                    {"op": "paint_texture", "tile": "Lrok", "shape": "polyline", "points": [[-1200, 0], [1200, 0]], "radius": 220},
                    {"op": "paint_cliff", "x": -900, "y": 900, "radius": 320, "layer": 3},
                    {"op": "carve_ramp", "x": -620, "y": 900, "radius": 220},
                    {"op": "place_scene_preset", "preset": "camp_campfire", "x": -1100, "y": -600},
                    {"op": "scatter_doodads", "type_id": "LTlt", "x": -1200, "y": 1100, "radius": 520, "count": 12, "min_spacing": 140, "seed": 5},
                    {"op": "place_units", "formation": "line", "type_id": "hfoo", "player": 0, "x": -950, "y": 0, "count": 3, "spacing": 120},
                    {"op": "upsert_regions", "items": [{"name": "MidBridge", "left": -320, "bottom": -320, "right": 320, "top": 320, "color": "#22C55E"}]},
                    {"op": "paint_wpm_pathing", "x": 0, "y": 0, "radius": 180, "flag": "block_all"},
                    {"op": "auto_fix_pathing", "connect_spawns": True, "bridge_width": 256},
                ]
                res_ops = _call_while_pumping(
                    lambda: call_terrain_ai(cfg, "ops", {"ops": ops_batch, "label": "端到端山谷测试", "auto_save": True}, port=live_port)
                )
                self.assertTrue(res_ops["ok"], f"ops failed: {res_ops}")
                self.assertEqual(res_ops["applied_count"], len(ops_batch))
                self.assertGreater(len(page._doodads), 5)
                self.assertGreaterEqual(len(page._units), 5)
                self.assertTrue(any(r.name == "MidBridge" for r in page._regions))

                # GET /audit：经过 auto_fix_pathing 自动修桥后，两个出生点必须完全连通！
                aud = _call_while_pumping(lambda: call_terrain_ai(cfg, "audit", port=live_port))
                self.assertTrue(aud["ok"])
                self.assertTrue(aud["spawns_all_connected"], f"Spawns should be connected after auto_fix_pathing: {aud}")

                # POST /camera & /snapshot
                cam_r = _call_while_pumping(
                    lambda: call_terrain_ai(cfg, "camera", {"x": 0, "y": 0, "distance": 2400, "pitch_deg": 65}, port=live_port)
                )
                self.assertTrue(cam_r["ok"])
                self.assertAlmostEqual(page.gl_view.cam.distance, 2400.0, delta=1.0)

                snap_out = proj / "snap_live.png"
                page.resize(960, 640)
                page.show()
                app.processEvents()
                sn = _call_while_pumping(
                    lambda: call_terrain_ai(
                        cfg,
                        "snapshot",
                        {"mode": "both", "pathing_overlay": "basic", "out_path": str(snap_out)},
                        port=live_port,
                    )
                )
                self.assertTrue(sn["ok"])
                td_p = Path(sn["topdown_path"])
                v3_p = Path(sn["viewport_3d_path"])
                self.assertTrue(td_p.is_file())
                self.assertTrue(v3_p.is_file())
                with Image.open(td_p) as im:
                    self.assertGreaterEqual(im.width, 256)
                    self.assertGreaterEqual(im.height, 256)
                with Image.open(v3_p) as im3:
                    self.assertGreaterEqual(im3.width, 200)
                    # 回归防黑屏校验：含装饰物批量渲染的 3D 视口不能全黑（防止 glNormalPointer 等 GL 异常中断 paintGL）
                    ext = im3.convert("RGB").getextrema()
                    self.assertGreater(max(hi for _lo, hi in ext), 20, f"3D viewport rendered pure black! extrema={ext}")

                # POST /undo & /redo：整批 AI 操作一次撤销回到初始 0 装饰物 / 2 出生点
                un = _call_while_pumping(lambda: call_terrain_ai(cfg, "undo", port=live_port))
                self.assertTrue(un["ok"] and un["undone"])
                self.assertEqual(len(page._doodads), 0)
                self.assertEqual(len(page._units), 2)
                self.assertEqual(len(page._regions), 0)

                re_r = _call_while_pumping(lambda: call_terrain_ai(cfg, "redo", port=live_port))
                self.assertTrue(re_r["ok"] and re_r["redone"])
                self.assertGreater(len(page._doodads), 5)

                page.stop_ai_bridge()
                self.assertFalse(page._ai_bridge.is_running)
            finally:
                page.stop_ai_bridge()
                page.close()

            # 2. 标准 MCP JSON-RPC 2.0（桌面端关闭 -> 自动离线改盘模式）
            dead_port = 15698
            init_resp = handle_mcp_request(cfg, dead_port, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(init_resp["result"]["serverInfo"]["name"], "war3py-terrain-mcp")

            list_resp = handle_mcp_request(cfg, dead_port, {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            tools = list_resp["result"]["tools"]
            self.assertGreaterEqual(len(tools), 10)

            call_scene = handle_mcp_request(
                cfg,
                dead_port,
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "terrain_inspect_scene", "arguments": {"grid": 8}}},
            )
            self.assertFalse(call_scene["result"]["isError"])
            scene_json = json.loads(call_scene["result"]["content"][0]["text"])
            self.assertEqual(scene_json["mode"], "offline_disk")

            call_ops = handle_mcp_request(
                cfg,
                dead_port,
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "terrain_apply_ops",
                        "arguments": {
                            "ops": [
                                {"op": "place_doodads", "items": [{"type_id": "LTlt", "x": 200, "y": 200}]},
                                {"op": "mirror_scene", "mode": "rot_180", "include_terrain": False, "include_doodads": True, "include_units": False},
                            ],
                            "label": "离线 MCP 镜像",
                        },
                    },
                },
            )
            self.assertFalse(call_ops["result"]["isError"])
            ops_json = json.loads(call_ops["result"]["content"][0]["text"])
            self.assertEqual(ops_json["mode"], "offline_disk")
            self.assertTrue(ops_json["saved"])

            # 3. MCP 配置生成 & CLI 解析检查
            snippet = json.loads(build_mcp_config_snippet(15680, str(proj), "ai_demo"))
            self.assertIn("war3py-terrain", snippet["mcpServers"])
            self.assertIn("15680", build_ai_prompt_guide(15680, str(proj), "ai_demo"))

            parser = build_parser()
            a1 = parser.parse_args(["--project", str(proj), "--map", "ai_demo", "terrain-mcp", "--port", "15680"])
            self.assertEqual(a1.command, "terrain-mcp")
            self.assertEqual(a1.port, 15680)
            a2 = parser.parse_args(["terrain-ai", "snapshot", "--mode", "topdown", "--pathing", "basic", "--offline"])
            self.assertEqual(a2.command, "terrain-ai")
            self.assertEqual(a2.action, "snapshot")
            self.assertTrue(a2.offline)


class TestStaticTerrain(unittest.TestCase):
    """用内存中的临时项目隔离地图、生成文件及游戏运行时。"""

    @staticmethod
    def _w3e() -> bytes:
        import struct

        header = struct.pack("<4sIcII4sI4sIIff", b"W3E!", 11, b"L", 1, 1, b"Ldrt",
                             1, b"CLdi", 3, 2, -128.0, -64.0)
        # 左下低坡仅受右邻影响。右下与左上不相邻，左上不是坡面。
        vertices = [
            (8192, 0x10, 2), (8192, 0x10, 3), (8191, 0x10, 2),
            (8192, 0, 6), (8193, 0, 2), (65535, 0, 15),
        ]
        return header + b"".join(
            struct.pack("<HHBBB", ground, 0x2000, flags | 3, 7, 0xA0 | level)
            for ground, flags, level in vertices
        )

    def _module(self, name, path):
        from types import ModuleType

        module = ModuleType(name)
        module.__file__ = str(path)
        module.__package__ = name.rpartition(".")[0]
        sys.modules[name] = module
        exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), vars(module))
        return module

    def setUp(self):
        from types import SimpleNamespace
        from unittest.mock import patch

        self.enterContext(patch.dict(sys.modules))
        self.base = STUDIO_ROOT / "tools/templates/project_base"
        self.exporter = self._module("war3py_studio.static_terrain", PKG_ROOT / "static_terrain.py")
        self.script = self._module("export_static_terrain", self.base / "scripts/export_static_terrain.py")
        self.root = Path("virtual_project")
        self.cfg = SimpleNamespace(
            project_path=self.root, project_dir=str(self.root), map_name="山谷",
            map_lni_dir=self.root / "dist/maps/山谷", release_dir=self.root / "release",
        )
        self.w3e = self.cfg.map_lni_dir / "map/war3map.w3e"
        self.output = self.root / "src/data/static_terrain_height.py"

    def _runner(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        for name in ("blank_map", "config", "project_meta", "path_sync", "obfuscation_plugin"):
            sys.modules["war3py_studio." + name] = MagicMock()
        runner = self._module("war3py_studio.runner", PKG_ROOT / "runner.py")
        runner.find_workspace_root = lambda: self.root
        sys.modules["war3py_studio.path_sync"].resolve_module_root.return_value = self.root / "src"
        runner.load_project_meta = lambda *a, **kw: SimpleNamespace(
            version="1.0", real_name="test", auto_bump_version=False,
        )
        return runner

    def _virtual_project(self):
        from unittest.mock import patch

        self.files = {self.w3e: self._w3e()}
        self.dirs = {self.root, self.root / "src", self.output.parent, self.cfg.map_lni_dir}
        self.writes = []

        def write(path, source, **kwargs):
            self.writes.append(path)
            self.files[path] = source

        for name, method in {
            "is_file": lambda p: p in self.files,
            "is_dir": lambda p: p in self.dirs,
            "read_bytes": lambda p: self.files[p],
            "read_text": lambda p, **kw: self.files[p],
            "write_text": write,
            "mkdir": lambda p, **kw: self.dirs.add(p),
        }.items():
            self.enterContext(patch.object(Path, name, method))

    def test_parse_ramps_and_module_round_trip(self):
        import hashlib

        raw = self._w3e()
        sources = []
        for exporter in (self.exporter, self.script):
            parsed = exporter.parse_w3e_bytes(raw)
            source = exporter.render_static_terrain_module(
                parsed, map_name="山'谷", source_sha256=hashlib.sha256(raw).hexdigest(),
            )
            sources.append(source)
            ns = {}
            exec(source, ns)
            grid = ns["load_height_grid"]()
            self.assertIs(grid, ns["load_height_grid"]())
            self.assertEqual(ns["MAP_NAME"], "山'谷")
            self.assertEqual(grid[:5], (3, 2, -128.0, -64.0, 128.0))
            self.assertEqual(grid[5].typecode, "f")
            self.assertEqual(list(grid[5]), [64, 128, 63.75, 512, 0.25, 8191.75])
        self.assertEqual(*sources)

    def test_ramp_neighbors_do_not_wrap_or_cross_diagonals(self):
        import struct

        # 右下坡只能受正上方的 4 级坡影响，不取跨行的 8 或对角的 7。
        levels = [2, 2, 2, 8, 7, 4]
        raw = self._w3e()[:-42] + b"".join(
            struct.pack("<HHBBB", 8192, 0, 0x10, 0, level) for level in levels
        )
        parsed = self.exporter.parse_w3e_bytes(raw)
        self.assertEqual(struct.unpack("<6h", parsed["heights_q"]), (1536, 1280, 512, 3072, 2816, 1792))

    def test_parse_rejects_invalid_inputs(self):
        raw = self._w3e()
        for invalid in (b"", b"bad!" + raw[4:], raw[:4] + b"\x0c" + raw[5:], raw[:-1],
                        raw[:13] + b"\xff" * 4 + raw[17:]):
            with self.assertRaises(ValueError):
                self.exporter.parse_w3e_bytes(invalid)

    def test_standalone_cli_and_map_selection(self):
        from unittest.mock import patch

        self._virtual_project()
        self.enterContext(patch.object(Path, "resolve", lambda p: p))
        self.enterContext(patch.object(Path, "glob", lambda p, pattern: list(self.files)))
        self.assertEqual(self.script.find_map_w3e(self.root), ("山谷", self.w3e))
        other = self.root / "dist/maps/other/map/war3map.w3e"
        self.files[other] = self._w3e()
        self.assertEqual(self.script.export_static_terrain(self.root)[0], "missing")
        self.assertEqual(self.script.find_map_w3e(self.root, "山谷"), ("山谷", self.w3e))
        self.script.__file__ = str(self.root / "scripts/export_static_terrain.py")
        args = ["export_static_terrain.py", "山谷", "--w3e", str(self.w3e), "--out", str(self.output)]
        with patch.object(sys, "argv", args), patch("builtins.print"):
            self.assertEqual(self.script.main(), 0)
            self.assertEqual(self.script.main(), 0)
        self.assertEqual(self.writes, [self.output])
        self.assertEqual(self.exporter.export_static_terrain(self.root, map_name="山谷")[0], "skip")

    def test_sync_idempotence_and_fallback(self):
        runner = self._runner()
        self._virtual_project()
        logs = []

        def sync():
            return runner.sync_static_terrain_height(self.cfg, lambda level, msg: logs.append(level))

        self.assertTrue(sync())
        self.assertTrue(sync())
        self.assertEqual(self.writes, [self.output])
        self.assertEqual(logs, ["OK"])
        first = self.files[self.output]
        self.files[self.w3e] = self._w3e()[:-1] + b"\xa2"
        self.assertTrue(sync())
        self.assertNotEqual(first, self.files[self.output])
        self.dirs.remove(self.output.parent)
        self.assertFalse(sync())
        self.dirs.add(self.root / "data")
        self.assertTrue(sync())
        self.assertEqual(self.writes[-1], self.root / "data/static_terrain_height.py")
        self.files[self.w3e] = b"invalid"
        self.assertFalse(sync())
        del self.files[self.w3e]
        self.assertFalse(sync())
        self.assertEqual(logs, ["OK", "OK", "OK", "WARN"])

    def test_dev_launch_sync_without_table_changes(self):
        from unittest.mock import Mock

        runner = self._runner()
        self._virtual_project()
        self.cfg.tools_path = Path("tools")
        self.cfg.auto_obj_before_run = self.cfg.enable_debug = False
        self.cfg.kkwe_launch_exe = Mock()
        self.cfg.kkwe_launch_exe.is_file.return_value = True
        self.cfg.map_w3x_path = Mock()
        self.cfg.map_w3x_path.is_file.return_value = False
        runner._is_tables_newer_than_data = lambda cfg: False
        runner._auto_compile_blueprints = lambda *args, **kwargs: True
        # 仅进入启动准备阶段，在检查待启动地图时退出。
        self.assertFalse(runner.smart_run_map(self.cfg, on_log=lambda *args: None))
        self.assertEqual(self.writes, [self.output])

    def test_init_copies_scripts_and_generates_fresh_grid(self):
        from unittest.mock import Mock, patch

        runner = self._runner()
        self._virtual_project()
        self.files.clear()
        self.dirs.clear()
        self.cfg.tools_path = Path("tools")
        self.cfg.tools_dir = self.cfg.python32_dir = self.cfg.war3_dir = self.cfg.kkwe_dir = ""
        self.cfg.enable_debug = False
        self.cfg.w3pack_exe = self.cfg.w2l_exe = Mock()
        self.cfg.w3pack_exe.is_file.return_value = False
        base = self.cfg.tools_path / "templates/project_base"
        self.dirs.update([base, base / "scripts", base / "data", base.parent / "runtime"])
        runner.ensure_project_venv = Mock()
        runner.run_parse_tables = Mock()
        runner.StudioConfig.return_value = self.cfg
        runner.generate_blank_python_map.side_effect = lambda **kw: self.files.update({self.w3e: self._w3e()})
        with patch.object(Path, "exists", return_value=False), patch.object(runner.shutil, "copytree") as copy:
            self.assertTrue(runner.init_new_project(self.root, "山谷", cfg=self.cfg, on_log=lambda *args: None))
        copy.assert_any_call(base / "scripts", self.root / "scripts", dirs_exist_ok=True)
        data_copy = next(call for call in copy.call_args_list if call.args[0] == base / "data")
        self.assertIn(self.output.name, data_copy.kwargs["ignore"]("", [self.output.name]))
        self.assertIn(self.output, self.files)

    def test_release_unpacks_once_before_script_pack(self):
        runner = self._runner()
        self._virtual_project()
        self.dirs.remove(self.cfg.map_lni_dir)
        raw = self.files.pop(self.w3e)
        calls = []

        def unpack(cfg, mode, **kwargs):
            self.assertIn(self.output.with_name("version.py"), self.files)
            calls.append(mode)
            self.dirs.add(cfg.map_lni_dir)
            self.files[self.w3e] = raw
            return 0

        def pack(*args, **kwargs):
            self.assertIn(self.output, self.files)
            calls.append("pack")
            return False, None, None  # 在调用外部打包程序之前结束测试

        runner.convert_map = unpack
        runner._auto_compile_blueprints = lambda *args, **kwargs: True
        runner.pack_release_dlls = pack
        self.assertFalse(runner.build_release(self.cfg, on_log=lambda *args: None))
        self.assertEqual(calls, ["lni", "pack"])

    def test_parse_tables_with_and_without_tables(self):
        from unittest.mock import patch

        tables = self._module("parse_tables", self.base / "scripts/parse_tables.py")
        tables.__file__ = str(self.root / "scripts/parse_tables.py")
        self._virtual_project()
        self.enterContext(patch.object(Path, "resolve", lambda p: p))
        self.enterContext(patch.object(Path, "glob", lambda p, pattern: [self.w3e]))
        self.enterContext(patch.object(Path, "rglob", lambda p, pattern: []))
        with patch("builtins.print"):
            self.assertEqual(tables.main(), 0)
            self.assertIn(self.output, self.files)
            del self.files[self.output]
            self.dirs.add(self.root / "tables")
            self.assertEqual(tables.main(), 0)
            self.assertIn(self.output, self.files)
            self.files[self.w3e] = b"invalid"
            self.assertEqual(tables.main(), 0)

    def _terrain(self):
        from types import SimpleNamespace

        sys.modules.update({
            "core.m01_platform": SimpleNamespace(in_war3=lambda: True, rand_float=None),
            "core.m02_event": SimpleNamespace(bus=None),
            "core.m04_object_manager": SimpleNamespace(ObjectManager=None),
            "core.m05_timer": SimpleNamespace(FrameTimer=None, loop=None),
            "core.m12_unit": SimpleNamespace(Unit=None),
            "war3": SimpleNamespace(japi=SimpleNamespace(), common_jass=SimpleNamespace()),
            "data.static_terrain_height": None,
        })
        return self._module("core.m18_terrain", self.base / "core/m18_terrain.py")

    def test_generated_module_drives_offline_ground_height(self):
        from types import ModuleType

        terrain = self._terrain()
        terrain.in_war3 = lambda: False
        self._virtual_project()
        status, path, _ = self.exporter.export_static_terrain(self.root, map_name=self.cfg.map_name)
        self.assertEqual(status, "ok")
        generated = ModuleType("data.static_terrain_height")
        exec(self.files[path], vars(generated))
        sys.modules[generated.__name__] = generated
        mgr = terrain.TerrainManager()
        mgr.init()
        self.assertEqual(mgr.get_ground_z(-128, -64), 64.0)
        self.assertEqual(mgr.get_ground_z(-64, 0), (64.0 + 0.25) / 2)
        self.assertEqual(mgr.get_terrain_z(-64, 0), 0.0)

    def test_grid_sampling_and_static_priority(self):
        from types import SimpleNamespace
        from unittest.mock import Mock

        module = self._terrain()
        grid = module.StaticHeightGrid(2, 2, -1, -1, 4, [0, 4, 8, 20])
        self.assertEqual(grid.sample(2, 0), 7)
        self.assertEqual(grid.sample(0, 2), 9)
        self.assertEqual(grid.sample(1, 1), 10)
        self.assertEqual(grid.sample(-9, 1), 4)
        self.assertEqual(grid.sample(9, 9), 20)
        loader = Mock(return_value=(2, 2, 0, 0, 128, [10, 20, 30, 40]))
        sys.modules["data.static_terrain_height"] = SimpleNamespace(load_height_grid=loader)
        sys.modules["war3"].japi.MMR_GetStaticTerrainZ = lambda x, y: 55
        mgr = module.TerrainManager()
        mgr.init()
        loader.assert_called_once_with()
        self.assertTrue(mgr.has_static_terrain_z())
        self.assertEqual(mgr.get_ground_z(0, 0), 10)
        mgr.set_static_height_grid(grid)
        mgr.set_z_checker(lambda x, y: 22)
        mgr.set_static_z_checker(lambda x, y: 33)
        self.assertEqual(mgr.get_static_terrain_z(1, 1), 33)
        self.assertEqual(mgr.get_terrain_z(1, 1), 22)
        mgr.set_static_z_checker(None)
        self.assertEqual(mgr.get_static_terrain_z(1, 1), 22)
        mgr.set_z_checker(None)
        self.assertEqual(mgr.get_static_terrain_z(1, 1), 10)
        sys.modules["data.static_terrain_height"] = None
        mgr.reset_checkers()
        self.assertEqual(mgr.get_static_terrain_z(1, 1), 55)

    def test_dynamic_fallback_and_reset(self):
        from unittest.mock import Mock

        module = self._terrain()
        mgr = module.TerrainManager()
        cj = sys.modules["war3"].common_jass
        japi = sys.modules["war3"].japi
        cj.GetWorldBounds = lambda: None
        cj.Location = lambda x, y: 123
        cj.MoveLocation = Mock()
        cj.GetLocationZ = lambda loc: 40
        cj.MHGame_GetAxisZ = lambda x, y: 30
        japi.DzGetTerrainZ = lambda x, y: 20
        japi.MHGame_GetAxisZ = lambda x, y: 0
        mgr.init()
        self.assertFalse(mgr.has_static_terrain_z())
        self.assertEqual(mgr.get_static_terrain_z(1, 2), 0)
        japi.MHGame_GetAxisZ = Mock(side_effect=RuntimeError)
        mgr.reset_checkers()
        self.assertEqual(mgr.get_terrain_z(1, 2), 20)
        del japi.DzGetTerrainZ
        mgr.reset_checkers()
        self.assertEqual(mgr.get_terrain_z(1, 2), 30)
        del cj.MHGame_GetAxisZ
        mgr.reset_checkers()
        self.assertEqual(mgr.get_terrain_z(1, 2), 40)
        cj.MoveLocation.assert_called_once_with(123, 1.0, 2.0)
        module.in_war3 = lambda: False
        self.assertEqual(mgr.get_terrain_z(1, 2), 0.0)


class TestWar3RenderingAlignment(unittest.TestCase):
    """回归验证魔兽 1.27a 渲染对齐能力：BLP1 1/4-bit Alpha、WPM 装饰物 pathTex 合入、SHD 阴影烘焙与 MDX/DNC 扩展。"""

    def test_blp1_paletted_1bit_and_4bit_alpha(self) -> None:
        import struct
        import numpy as np
        from war3py_studio.terrain_editor.blp_codec import decode_blp1

        def _make_blp(alpha_bits: int, w: int, h: int, idx_bytes: bytes, alpha_bytes: bytes) -> bytes:
            pal = b"".join(struct.pack("<BBBB", 10, 20, 30, 0) for _ in range(256))
            mip_off = 156 + 1024
            blob = idx_bytes + alpha_bytes
            hdr = struct.pack(
                "<4sIIIIII16I16I",
                b"BLP1", 1, alpha_bits, w, h, 5, 0,
                mip_off, *([0] * 15),
                len(blob), *([0] * 15),
            )
            return hdr + pal + blob

        # 1-bit alpha: 8 pixels, LSB-first 0b10100101 -> [1,0,1,0,0,1,0,1]
        im1 = decode_blp1(_make_blp(1, 4, 2, bytes([0] * 8), bytes([0b10100101])))
        self.assertIsNotNone(im1)
        arr1 = np.array(im1, dtype=np.uint8)
        self.assertEqual(arr1[:, :, 3].ravel().tolist(), [255, 0, 255, 0, 0, 255, 0, 255])

        # 4-bit alpha: 4 pixels -> nibbles 0xF0, 0x83 -> [0, 15, 3, 8] * 17
        im4 = decode_blp1(_make_blp(4, 2, 2, bytes([0] * 4), bytes([0xF0, 0x83])))
        self.assertIsNotNone(im4)
        arr4 = np.array(im4, dtype=np.uint8)
        self.assertEqual(arr4[:, :, 3].ravel().tolist(), [0, 255, 51, 136])

    def test_wpm_objects_overlay_and_shd_shadow_baker(self) -> None:
        import numpy as np
        from war3py_studio.terrain_editor.store import (
            PlacedDoodad,
            PlacedUnit,
            W3eMap,
            build_objects_wpm_overlay,
        )
        from war3py_studio.terrain_editor.shadow_baker import bake_war3_shadow_map

        gw, gh = 17, 17
        tot = gw * gh
        w3e = W3eMap(
            version=11, tileset=b"L", custom_tileset=0,
            ground_tiles=["Ldrt"], cliff_tiles=["CLdi"],
            grid_w=gw, grid_h=gh, center_x=-1024.0, center_y=-1024.0,
            ground_heights=[0x2000] * tot, water_raws=[0x2000] * tot,
            flags_and_texs=[0x00] * tot, details=[0] * tot, cliff_and_layers=[0xF2] * tot,
        )
        # 中心建一圈高台制造悬崖阴影
        for gy in range(6, 11):
            for gx in range(6, 11):
                w3e.set_layer(gx, gy, 3)

        solid_2x2 = np.full((2, 2), 0x0A, dtype=np.uint8)
        bridge_2x2 = np.zeros((2, 2), dtype=np.uint8)
        doods = [
            PlacedDoodad(type_id="LTlt", variation=0, x=-512.0, y=-512.0, z=0.0, creation_id=1),
            PlacedDoodad(type_id="BRDG", variation=0, x=0.0, y=-256.0, z=0.0, creation_id=2),
        ]
        dmeta = {
            "LTlt": {"path_tex": "solid", "walkable": "0", "shadow": "1", "radius": "48"},
            "BRDG": {"path_tex": "bridge", "walkable": "1", "shadow": "0"},
        }
        units = [PlacedUnit(type_id="htow", x=512.0, y=512.0, z=0.0, creation_id=1)]
        umeta = {"htow": {"path_tex": "solid", "is_bldg": "1", "shadow_w": "200", "shadow_h": "200"}}

        block_ov, walk_clr = build_objects_wpm_overlay(
            w3e, doods, dmeta,
            lambda pt: solid_2x2 if pt == "solid" else bridge_2x2,
            units=units, unit_meta_map=umeta,
        )
        merged = w3e.build_wpm_grid(apply_override=True, extra_path_overlay=block_ov, walkable_clear_mask=walk_clr)
        # (-512, -512) 对应 WPM (16, 16) 附近必须被树木 0x0A 阻挡
        self.assertEqual(merged[16 * w3e.wpm_w + 16], 0x0A)
        # 手刷覆盖优先级高于装饰物 pathTex
        w3e.set_wpm_override(16, 16, 0x00)
        merged2 = w3e.build_wpm_grid(apply_override=True, extra_path_overlay=block_ov, walkable_clear_mask=walk_clr)
        self.assertEqual(merged2[16 * w3e.wpm_w + 16], 0x00)

        shd = bake_war3_shadow_map(w3e, doods, dmeta, units=units, unit_meta_map=umeta)
        self.assertEqual(len(shd), w3e.wpm_w * w3e.wpm_h)
        self.assertGreater(sum(1 for b in shd if b == 0xFF), 0)
        self.assertLess(sum(1 for b in shd if b == 0xFF), len(shd))

    def test_real_mpq_dnc_heroglow_and_weather(self) -> None:
        from war3py_studio.config import load_config
        from war3py_studio.terrain_editor.mdx_renderer import War3AssetLoader

        cfg = load_config()
        if not cfg.war3_dir or not Path(cfg.war3_dir).is_dir():
            self.skipTest("local War3 1.27a MPQ not configured")
        loader = War3AssetLoader()
        loader.configure(cfg.war3_dir, None, None)

        dnc = loader.load_dnc_lighting("L", is_unit=False, time_01=0.5)
        self.assertIsNotNone(dnc)
        self.assertGreater(dnc["sun_dir"][2], 0.3)

        wslk = loader.get_weather_slk()
        self.assertIn("RAhr", wslk)
        self.assertTrue(str(wslk["RAhr"].get("tex_path", "")).lower().endswith(".blp"))

        hamg = loader.load_mdx_textured(r"units\human\HeroArchMage\HeroArchMage", variation=0)
        self.assertIsNotNone(hamg)
        self.assertTrue(any(g.is_team_glow for g in hamg.geosets))
        self.assertTrue(any(g.filter_mode >= 3 for g in hamg.geosets))
        self.assertGreater(len(hamg.emitters2), 0)

        torch = loader.load_mdx_textured(r"Doodads\LordaeronSummer\Props\TorchHuman\TorchHuman", variation=0)
        self.assertIsNotNone(torch)
        self.assertGreater(len(torch.lights), 0)
        self.assertGreater(len(torch.emitters2), 0)

    def test_unescaped_unit_json_native_mpq_model_path(self) -> None:
        from war3py_studio.config import load_config
        from war3py_studio.object_editor.store import load_map_objects, unquote_lni_value
        from war3py_studio.terrain_editor.mdx_renderer import War3AssetLoader

        with tempfile.TemporaryDirectory(prefix="w3unit_path_") as td:
            mdir = Path(td)
            (mdir / "objects").mkdir(parents=True)
            (mdir / "objects" / "unit.json").write_text(
                '{"H001": {"_parent": "Hpal", "Name": "破晓圣裁官", "file": "units\\\\human\\\\ArthaswithSword\\\\ArthaswithSword.mdl"}}\n',
                encoding="utf-8",
            )
            entries = load_map_objects(mdir, "unit")
            self.assertEqual(len(entries), 1)
            decoded = unquote_lni_value(entries[0].fields["file"])
            self.assertEqual(decoded, r"units\human\ArthaswithSword\ArthaswithSword.mdl")
            self.assertEqual(
                War3AssetLoader._normalize_asset_path(entries[0].fields["file"].strip('"')),
                r"units\human\ArthaswithSword\ArthaswithSword.mdl",
            )

        cfg = load_config()
        if cfg.war3_dir and Path(cfg.war3_dir).is_dir():
            loader = War3AssetLoader()
            loader.configure(cfg.war3_dir, None, None)
            self.assertIsNotNone(loader.load_mdx_textured(r"units\human\ArthaswithSword\ArthaswithSword.mdl"))
            self.assertIsNotNone(loader.load_mdx_textured(r"units\\human\\ArthaswithSword\\ArthaswithSword.mdl"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
