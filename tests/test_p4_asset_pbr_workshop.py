import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PySide6.QtWidgets import QApplication, QWidget, QCheckBox, QComboBox
from PySide6.QtCore import QThreadPool
from war3py_studio.qt_ui.asset_pbr_browser_widget import AssetPbrBrowserWidget
from war3py_studio.qt_ui.scene_editor_page import SceneEditorPage


class WorkshopTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_grid(self):
        browser = AssetPbrBrowserWidget(self.root / "absent")
        self.addCleanup(browser.deleteLater)
        grid = browser.grid
        self.assertEqual(grid.count(), 0)
        browser.set_project_dir(self.root)
        self.assertEqual(grid.count(), 0)
        for ext in ("glb", "mdx", "png", "dds", "blp", "tga", "mmrfx", "mmrs", "txt"):
            (self.root / ("Stone." + ext)).write_text("placeholder")
        browser.refresh()
        browser.show()
        self.app.processEvents()

        def visible():
            return [i for i in range(grid.count()) if not grid.item(i).isHidden()]

        for i, count in enumerate((8, 2, 4, 2)):
            browser.categories.setCurrentIndex(i)
            self.assertEqual(len(visible()), count)
        browser.categories.setCurrentIndex(2)
        browser.search.setText("STONE.PnG")
        self.assertEqual(len(visible()), 1)
        selected, pushed = [], []
        browser.asset_selected.connect(selected.append)
        grid.setCurrentRow(visible()[0])
        self.assertTrue(selected[0]["has_dds"])
        self.assertEqual(selected[0]["size"], 11)
        browser.push_button.click()
        browser.p4_config_pushed.connect(pushed.append)
        browser.params.controls["rain_puddle_strength"].setValue(72)
        browser.params.controls["local_shadow_enabled"].setChecked(True)
        browser.push_button.click()
        self.assertEqual(pushed, [browser.p4_config()])
        self.assertEqual(pushed[0]["rain_puddle_strength"], .72)
        self.assertTrue(pushed[0]["local_shadow_enabled"])
        browser.close()

    def test_bake_once(self):
        assets = self.root / "assets"
        assets.mkdir()
        (assets / "a.png").write_text("placeholder")
        browser = AssetPbrBrowserWidget(self.root)
        self.addCleanup(browser.deleteLater)

        def fake_bake(folder):
            (folder / "a.dds").write_text("dds")
            return {"ok": True}

        with patch("war3py_studio.core.bc_texture_baker.bake_project_textures", side_effect=fake_bake) as bake:
            browser.bake()
            browser.bake()
            self.assertTrue(QThreadPool.globalInstance().waitForDone(3000))
            self.app.processEvents()
            bake.assert_called_once_with(assets)
        self.assertTrue(browser.bake_button.isEnabled())
        self.assertIn("11 B → DDS 3 B", browser.status.text())

    def test_volume(self):
        cfg = SimpleNamespace(project_path=str(self.root), tools_path=self.root,
                              project_dir=self.root, map_lni_dir=None)
        page = SceneEditorPage(lambda: cfg)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.shutdown)
        self.assertEqual(page.tabs.tabText(page.tabs.indexOf(page.asset_browser)), "资产与 PBR 工坊")
        page.doc.add_item("volumes", "global")
        volume = page.doc.list_items("volumes")[-1]
        values = dict(local_shadow_enabled=True, local_shadow_strength=.6,
                      rain_puddle_strength=.5, snow_cover_strength=.4,
                      footprint_decals=True, sscs_strength=.3, reverb_preset=4, reverb_wet=.65)
        for name in values:
            volume["profile"].pop(name, None)
        page.refresh()
        page.select("volumes", volume["id"])

        def control(name):
            return page.scroll.widget().findChild(QWidget, "volume_" + name)

        for name, value in values.items():
            widget = control(name)
            self.assertIsNotNone(widget, name)
            if isinstance(widget, QCheckBox):
                self.assertFalse(widget.isChecked())
                widget.setChecked(value)
            elif isinstance(widget, QComboBox):
                self.assertEqual(widget.currentIndex(), 0)
                widget.setCurrentIndex(value)
            else:
                self.assertEqual(widget.value(), 0)
                widget.setValue(value)
            self.assertEqual(page.current()["profile"][name], value)
        path = self.root / "test.scene.json"
        page.doc.save(path)
        page.reset_doc(page.Document.from_file(path))
        page.select("volumes", volume["id"])
        for name, value in values.items():
            widget = control(name)
            actual = (widget.isChecked() if isinstance(widget, QCheckBox) else
                      widget.currentIndex() if isinstance(widget, QComboBox) else widget.value())
            self.assertEqual(actual, value, name)
        page.client = SimpleNamespace(send_re_set_p4_config=Mock(return_value=True))
        page.connected = True
        try:
            page.asset_browser.params.controls["rain_puddle_strength"].setValue(85)
            page.asset_browser.push_button.click()
            self.assertEqual(page.current()["profile"]["rain_puddle_strength"], .85)
            self.assertEqual(page.current()["profile"]["snow_cover_strength"], .4)
            page.client.send_re_set_p4_config.assert_called_once()
        finally:
            page.connected = False
            page.client = None

    def test_shader_preset(self):
        cfg = SimpleNamespace(project_path=str(self.root), tools_path=self.root,
                              project_dir=self.root, map_lni_dir=None)
        page = SceneEditorPage(lambda: cfg)
        self.addCleanup(page.deleteLater)
        self.addCleanup(page.shutdown)
        page.mutate("add_item", "materials")
        page.ide.pbr_panel.controls["metallic"].setValue(71)
        page.ide.pbr_pushed.emit(page.ide.pbr_panel.values())
        self.assertEqual(page.current()["floats"]["metallic"], .71)
        self.assertEqual(page.asset_browser.p4_config()["metallic"], .71)
