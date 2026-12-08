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
        self.assertEqual(len(loader.get_terrain_slk()), 177)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
