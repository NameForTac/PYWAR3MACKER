import os
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget

from war3py_studio.qt_ui.scene_editor_page import QtRenderEnginePage
from war3py_studio.qt_ui.shader_material_editor import ShaderMaterialEditorWidget
from war3py_studio.qt_ui.studio_viewport_core import Dx11LivePreviewHost, StudioWorld3DPreviewHost
from war3py_studio.qt_ui.theme import (
    build_qpalette, build_qss, get_workbench_paint_palette, is_palette_dark,
)
from war3py_studio.qt_ui.unit_timeline_workbench import QtUnitTimelineWorkbenchPage
from war3py_studio.qt_ui.vfx_composer_widget import QtVfxComposerWidget


THEMES = ("dark", "blue", "starlight", "sakura", "matcha")


class ThemeUnificationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_scopes_and_contrast(self):
        for key in THEMES:
            with self.subTest(theme=key):
                qss = build_qss(key)
                for name in ("RenderWorkbench", "timeline", "fxScroll", "vfxComposer",
                             "worldHost", "dx11Host", "viewportCanvas"):
                    self.assertIn("#" + name, qss)
                palette = build_qpalette(key)
                dark = key in ("dark", "starlight")
                self.assertEqual(is_palette_dark(palette), dark)
                colors = get_workbench_paint_palette(palette)
                if dark:
                    self.assertLess(colors["bg"].lightness(), 40)
                    self.assertGreater(colors["text"].lightness(), 200)
                else:
                    self.assertNotRegex(qss.lower(), "#0d111a|#141925")
                    self.assertGreater(colors["bg"].lightness(), 220)
                    self.assertLess(colors["text"].lightness(), 60)

    def test_widgets_and_live_switch(self):
        self.addCleanup(self.app.setStyleSheet, self.app.styleSheet())
        self.addCleanup(self.app.setPalette, self.app.palette())
        root = self.enterContext(TemporaryDirectory())
        cfg = SimpleNamespace(project_path=root, tools_path=root, war3_dir=root)
        shader = ShaderMaterialEditorWidget(root, root)
        editor = shader.editor
        editor.setPlainText("float x = 1;")
        scene = QtRenderEnginePage(lambda: cfg)
        timeline = QtUnitTimelineWorkbenchPage(lambda: cfg)
        composer = QtVfxComposerWidget()
        for widget in (scene, timeline, composer, shader, StudioWorld3DPreviewHost(lambda: cfg),
                       Dx11LivePreviewHost(lambda: None)):
            self.addCleanup(widget.deleteLater)
            self.addCleanup(widget.close)
            widget.ensurePolished()
            for child in [widget, *widget.findChildren(QWidget)]:
                self.assertNotRegex(child.styleSheet().lower(), "#0d111a|#10141f|#141925")
        self.addCleanup(timeline.shutdown)
        shader.show()
        for key in THEMES:
            with self.subTest(theme=key):
                palette = build_qpalette(key)
                self.app.setPalette(palette)
                self.app.setStyleSheet(build_qss(key))
                self.app.processEvents()
                colors = get_workbench_paint_palette(palette)
                formats = editor.document().firstBlock().layout().formats()
                self.assertEqual(formats[0].format.foreground().color(), colors["keyword"])
                selections = editor.extraSelections()
                self.assertEqual(selections[0].format.background().color(), colors["line"])
                self.assertFalse(editor.document().isModified())
                for canvas in (scene.canvas, timeline.timeline):
                    self.assertEqual(is_palette_dark(canvas.palette()), is_palette_dark(palette))
