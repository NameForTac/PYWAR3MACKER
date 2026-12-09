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

WAR3_DIR = Path(r"G:\War3_1.27a\Warcraft III Frozen Throne 1.27a publish")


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
        self.assertEqual(page.cmb_pathing.count(), 9)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
