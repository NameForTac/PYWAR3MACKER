"""Offscreen composer regressions. Keep screenshots in memory."""
import os
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QPushButton
from war3py_studio.qt_ui import vfx_composer_widget as ui
from war3py_studio.qt_ui.unit_timeline_workbench import _PathLabel


class ComposerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.editor = ui.QtVfxComposerWidget(embedded=True)
        self.addCleanup(self.editor.close)

    def test_toolbar_and_template(self):
        editor = self.editor
        texts = {w.text() for w in editor.findChildren(QPushButton)}
        self.assertFalse(texts.intersection({"导出 64 位事件 JSON", "保存 .mmrfx", "安全导出 v3"}))
        self.assertIn("✨ 导入 TsubuNova", texts)
        combo = editor.template_combo
        self.assertEqual(combo.currentIndex(), 0)
        index = combo.findData("dark4:abyss_meteor_storm")
        self.assertGreater(index, 0)
        combo.setCurrentIndex(index)
        combo.activated.emit(index)
        self.assertEqual(combo.currentIndex(), index)
        self.assertGreater(len(editor.export_document()["layers"]), 1)
        self.assertTrue(editor.apply_dark4_preset())
        self.assertEqual(combo.currentIndex(), index)
        self.assertIn("texture", editor._parameter_widgets)

    def test_path(self):
        label = _PathLabel()
        path = "D:/" + "very-long-folder/"*8 + "project"
        label.resize(label.fontMetrics().horizontalAdvance("D:/very-long-folder/…/project") + 32, 32)
        label.setText(path)
        self.assertEqual(label.toolTip(), path)
        self.assertIn("…", label.text())
        self.assertTrue(label.text().startswith("D:/") and label.text().endswith("project"), repr(label.text()))

    def test_disconnected(self):
        bridge = Mock(connected=False)
        self.editor.set_bridge(bridge)
        host = self.editor.dx11
        status = self.editor.live_status
        self.assertIn("待连接", status.text())
        self.assertFalse(self.editor.refresh_dx11_frame())
        self.assertIn("未连接魔兽实机", status.text())
        bridge.connected = lambda: False
        status.setText("idle")
        host._tick()
        self.assertEqual(status.text(), "idle")
        bridge.request_re_dx11_preview_frame.assert_not_called()
        bridge.connected = lambda: True
        bridge.request_re_dx11_preview_frame.return_value = False
        host.request()
        self.assertEqual(status.text(), "实机暂不支持或繁忙，截图请求未受理")

    def test_gradient(self):
        curve = ui.VfxCurveCanvas()
        curve.resize(540, 180)
        curve.set_color_stops(["#ff0000ff", "#00ff00ff", "#0000ffff", "#ffffff00"])
        image = curve.grab().toImage()
        colors = {image.pixel(x, image.height()-25) for x in range(20, 520)}
        self.assertGreater(len(colors), 45)
        self.assertNotIn(QColor("#f59e0b").rgb(), colors)

    def test_frames_and_blending(self):
        canvas = ui.VfxPreviewCanvas()
        canvas.resize(420, 320)
        image = QImage(64, 32, QImage.Format_RGBA8888)
        image.fill(QColor(240, 0, 0, 160))
        for x in range(32, 64):
            for y in range(32):
                image.setPixelColor(x, y, QColor(0, 240, 0, 160))
        layer = dict(type="emitter", burst=1, rate=0, life=[1, 1], size=[100, 100],
                     texture="tile.png", flipbook=[2, 1], blend="alpha")
        canvas.paths["tile.png"] = "tile"
        canvas.images["tile"] = image
        canvas.set_document(dict(layers=[layer]))
        def center():
            return canvas.grab().toImage().pixelColor(210, 160)
        self.assertGreater(center().red(), 100)
        canvas.set_time(.6)
        self.assertGreater(center().green(), 100)
        alpha = center()
        layer.update(blend="additive", flipbook=dict(rows=1, cols=2, frames=2, fps=2))
        canvas.set_document(dict(layers=[layer]))
        self.assertGreater(center().blue(), alpha.blue())
        self.assertEqual(ui._sheet_uv(layer["flipbook"], .1, .6), (.5, 0, 1, 1))
        self.assertEqual(ui._sheet_uv([8, 8, 30], .8, .3), (.125, .125, .25, .25))

    def test_gl_texture_lifetime(self):
        renderer = Mock(textures={}, program=0, vao=0, vbo=0)
        renderer.canvas.images = {"sheet": QImage(8, 8, QImage.Format_RGBA8888)}
        gl_widget = ui.Vfx3DPreviewGLWidget
        with patch.object(ui, "GL") as gl:
            gl.glGenTextures.side_effect = [17, 18]
            gl.glTexImage2D.side_effect = [RuntimeError("upload failed"), None]
            with self.assertRaises(RuntimeError):
                gl_widget._texture(renderer, "sheet")
            gl.glDeleteTextures.assert_called_once_with([17])
            self.assertFalse(renderer.textures)
            for _ in range(2):
                self.assertEqual(gl_widget._texture(renderer, "sheet"), 18)
            self.assertEqual(gl.glGenTextures.call_count, 2)
            gl_widget.cleanup(renderer)
            gl_widget.cleanup(renderer)
            gl.glDeleteTextures.assert_called_with([18])
            self.assertEqual(gl.glDeleteTextures.call_count, 2)
            self.assertFalse(renderer.textures)

    def test_catalog_and_attachment(self):
        dialog = ui.TsubuNovaImportDialog(self.editor)
        self.assertGreaterEqual(dialog.listing.topLevelItemCount(), 364 + 88)
        dialog.kind.setCurrentIndex(dialog.kind.findData("flipbook"))
        self.assertGreaterEqual(dialog.listing.topLevelItemCount(), 88)
        dialog.kind.setCurrentIndex(0)
        dialog.search.setText("frost-prison")
        projects = [dialog.listing.topLevelItem(i) for i in range(dialog.listing.topLevelItemCount())
                    if dialog.listing.topLevelItem(i).data(0, ui.Qt.UserRole)["kind"] != "flipbook"]
        self.assertTrue(projects)
        self.assertNotIn("—", projects[0].text(2), str(projects[0].data(0, ui.Qt.UserRole).keys()))
        dialog.listing.setCurrentItem(projects[0])
        with patch.object(ui.baker, "_copy"):
            dialog._import()
        self.assertTrue(dialog.result(), dialog.status.text())
        self.assertTrue(any(layer.get("flipbook") for layer in self.editor.export_document()["layers"]))

    def test_frost_prison(self):
        editor = self.editor
        dialog = ui.TsubuNovaImportDialog(editor)
        dialog.kind.setCurrentIndex(dialog.kind.findData("flipbook"))
        dialog.search.setText("frost-prison")
        self.assertGreater(dialog.listing.topLevelItemCount(), 0, dialog.status.text())
        # Resolve the actual catalog PNG through the slug fallback without writing assets.
        with patch.object(ui.baker, "_copy"):
            result = editor.import_tsubunova_flipbook("frost-prison")
        self.assertEqual(result["meta"]["frames"], 64)
        self.assertTrue(editor._playback_timer.isActive())
        self.assertGreater(editor.playback_time, 0)
        editor.pause()
        canvas = ui.VfxPreviewCanvas(asset_dir=editor.asset_dir)
        canvas.resize(560, 360)
        blank = canvas.grab().toImage()
        canvas.set_document(dict(layers=editor.export_document()["layers"][:1]))
        canvas.set_time(editor.playback_time)
        image = canvas.grab().toImage()
        self.assertTrue(canvas.pixmaps)
        changed = sum(image.pixel(x, y) != blank.pixel(x, y)
                      for y in range(0, 360, 2) for x in range(0, 560, 2))
        self.assertGreater(changed, 100)
        canvas.set_time(.001)
        self.assertNotEqual(image, canvas.grab().toImage())

    def test_project(self):
        result = self.editor.import_tsubunova_project({"name": "Sample", "duration": 1, "layers": [{}]})
        self.assertEqual(self.editor.export_document()["name"], result["doc"]["name"])
        self.assertTrue(self.editor._playback_timer.isActive())
