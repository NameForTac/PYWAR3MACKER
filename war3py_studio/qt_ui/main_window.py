"""War3Py Studio Qt6 原生主窗口与启动入口。"""

from __future__ import annotations

import sys
import threading
from typing import Dict, List, Optional

from PySide6.QtCore import QLibraryInfo, Qt, QTimer, QTranslator
from PySide6.QtGui import QKeySequence, QShortcut, QSurfaceFormat
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, is_ai_terrain_enabled, is_blueprint_enabled
from ..config import DEFAULT_SHORTCUTS, StudioConfig, load_config
from ..object_editor.store import load_base_templates
from .code_structure_page import QtCodeStructurePage
from .object_page import QtObjectEditorPage
from .settings_dialog import QtSettingsDialog
from .update_dialog import QtUpdateDialog
from .terrain_page import QtTerrainEditorPage
from .theme import BackdropContainer, build_qpalette, build_qss, get_app_qicon
from .ui_designer_page import QtUIDesignerPage
from .workbench_page import QtWorkbenchPage


class War3PyMainWindow(QMainWindow):
    def __init__(self, cfg: StudioConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self._shortcuts: List[QShortcut] = []
        self._active_page = "workbench"
        self._pages: Dict[str, QWidget] = {}

        self.setWindowTitle(f"PY作图小助手 v{__version__} — 魔兽3 Python 作图工具箱 (Qt6 GPU)")
        self.setWindowIcon(get_app_qicon())
        self.resize(1360, 860)
        self.setMinimumSize(1080, 680)

        self._build_ui()
        self._build_tools_menu()
        self._apply_theme_and_backdrop()
        self._bind_shortcuts()

        # 后台静默预热物编模板缓存
        threading.Thread(target=self._prewarm_bg, daemon=True).start()

    def _prewarm_bg(self) -> None:
        try:
            load_base_templates(self.cfg.tools_path, "unit")
        except Exception:
            pass

    def _build_ui(self) -> None:
        self.backdrop = BackdropContainer(self)
        self.setCentralWidget(self.backdrop)

        root = QHBoxLayout(self.backdrop)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── 左侧毛玻璃导航栏 ──────────────────────────────────────────────────
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(188)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(12, 16, 12, 14)
        sl.setSpacing(6)

        # macOS 风格三色点
        dots = QHBoxLayout()
        dots.setSpacing(6)
        for c in ("#FF5F56", "#FFBD2E", "#27C93F"):
            d = QLabel()
            d.setFixedSize(11, 11)
            d.setStyleSheet(f"background:{c}; border-radius:5px;")
            dots.addWidget(d)
        dots.addStretch(1)
        sl.addLayout(dots)
        sl.addSpacing(8)

        lbl_brand = QLabel("PY作图小助手")
        lbl_brand.setStyleSheet("font-size:16px; font-weight:800;")
        lbl_ver = QLabel(f"v{__version__} · Qt6 GPU")
        lbl_ver.setObjectName("Muted")
        sl.addWidget(lbl_brand)
        sl.addWidget(lbl_ver)
        sl.addSpacing(12)

        self._nav_btns: Dict[str, QPushButton] = {}
        nav_items = [
            ("workbench", "🏠  项目工作台"),
            ("objects", "🧩  物编编辑器"),
            ("terrain", "🗺  地形与单位 (GPU)"),
            ("render_engine", "🎬 渲染引擎"),
            ("unit_timeline", "🎬  动作与特效工作台"),
            ("ui_designer", "🎨  UI 设计器"),
            ("code_structure", "🗂  代码结构"),
        ]
        if is_ai_terrain_enabled():
            nav_items.insert(5, ("ai_terrain", "🧠  AI 地形设计器"))
        if is_blueprint_enabled():
            nav_items.insert(len(nav_items) - 1, ("blueprint", "🔌  蓝图编辑器"))
        for key, text in nav_items:
            b = QPushButton(text)
            b.setObjectName("NavBtn")
            b.setCheckable(True)
            b.setChecked(key == "workbench")
            b.clicked.connect(lambda _=False, k=key: self.switch_page(k))
            sl.addWidget(b)
            self._nav_btns[key] = b

        sl.addStretch(1)
        btn_update = QPushButton("🔄 检查更新")
        btn_update.clicked.connect(self.open_update_dialog)
        sl.addWidget(btn_update)

        btn_settings = QPushButton("⚙  系统设置")
        btn_settings.clicked.connect(self.open_settings)
        sl.addWidget(btn_settings)

        lbl_hint = QLabel("F5 单人 / Shift+F5 多人\nCtrl+S 保存 / Ctrl+, 设置")
        lbl_hint.setObjectName("Muted")
        lbl_hint.setStyleSheet("font-size:11px; margin-top:4px;")
        sl.addWidget(lbl_hint)

        root.addWidget(sidebar)

        # ── 右侧页面栈（按需懒加载物编页与 GPU 地形页） ───────────────────────
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)

        self.workbench = QtWorkbenchPage(lambda: self.cfg, self._on_project_changed)
        self._pages["workbench"] = self.workbench
        self.stack.addWidget(self.workbench)

    def _build_tools_menu(self) -> None:
        tools_menu = self.menuBar().addMenu("工具 / 调试")
        act_diff = tools_menu.addAction("联机异步 Diff 诊断仪...")
        act_diff.triggered.connect(self.open_desync_diff)
        act_gltf = tools_menu.addAction("导入 3D 模型 (GLB / FBX)...")
        act_gltf.triggered.connect(self.import_gltf)

    def open_desync_diff(self) -> None:
        from .desync_diff_dialog import QtDesyncDiffDialog
        dlg = QtDesyncDiffDialog(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.show()

    def import_gltf(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入 3D 模型 (GLB / FBX)",
            filter="3D 模型 (*.glb *.fbx *.gltf);;FBX 模型 (*.fbx);;glTF/GLB (*.glb *.gltf)",
        )
        if not path:
            return
        try:
            from pathlib import Path

            if Path(path).suffix.lower() == ".fbx":
                from ..core import fbx_importer
                manifest = fbx_importer.import_fbx_to_project(
                    path,
                    self.cfg.project_path,
                    bake_vat_check=True,
                    tools_dir=self.cfg.tools_path,
                )
            else:
                from ..core import gltf_importer
                manifest = gltf_importer.import_glb_to_project(path, self.cfg.project_path)
            summary = manifest.get("summary", {})
            anims = summary.get("animations") or []
            anim_txt = ", ".join(f"{a.get('name', 'anim')}({a.get('duration_ms', 0)}ms)" for a in anims[:4]) or "无"
            lines = [
                f"已导入 {manifest.get('source', path)}",
                f"网格 {summary.get('meshes', 0)} | 三角面 {summary.get('triangles', 0)} | 顶点 {summary.get('vertices', 0)} | 骨骼 {summary.get('bones', 0)}",
                f"动作轨道: {anim_txt}",
            ]
            vat = manifest.get("vat_check")
            if isinstance(vat, dict) and vat.get("available"):
                vat_ok = bool(vat.get("parsed") and vat.get("vat_bake_ok"))
                lines.append(
                    f"32位引擎 VAT 预检: {'通过' if vat_ok else '异常'} (顶点数={vat.get('vert_count', 0)}, 骨骼={vat.get('pose_bones', 0)})"
                )
            msg = "\n".join(lines)
            if hasattr(self, "workbench") and hasattr(self.workbench, "log"):
                self.workbench.log("OK", msg.replace("\n", " | "))
            QMessageBox.information(self, "3D 模型导入完成", msg)
        except Exception as exc:
            QMessageBox.critical(self, "3D 模型导入失败", str(exc))

    def _ensure_page(self, key: str) -> QWidget:
        if key in self._pages:
            return self._pages[key]
        if key == "objects":
            page = QtObjectEditorPage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_request_lni=lambda: self.workbench.convert_map("lni"),
                on_saved=self._on_objects_saved,
            )
            page.reload(force=True)
        elif key == "terrain":
            page = QtTerrainEditorPage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_request_lni=lambda: self.workbench.convert_map("lni"),
            )
            page.reload(force=True)
            if "render_engine" in self._pages:
                page.gl_view.set_re_scene_gizmos(self._pages["render_engine"].get_gizmo_snapshot())
        elif key == "unit_timeline":
            from .unit_timeline_workbench import QtUnitTimelineWorkbenchPage

            page = QtUnitTimelineWorkbenchPage(lambda: self.cfg, self.workbench.log)
        elif key == "render_engine":
            from .scene_editor_page import QtRenderEnginePage

            def sync_gizmos(snap):
                if "terrain" in self._pages:
                    self._pages["terrain"].gl_view.set_re_scene_gizmos(snap)

            page = QtRenderEnginePage(lambda: self.cfg, self.workbench.log, sync_gizmos)
            page.open_terrain.connect(lambda: self.switch_page("terrain"))
        elif key == "ai_terrain" and is_ai_terrain_enabled():
            from .ai_terrain_page import QtAITerrainDesignerPage

            page = QtAITerrainDesignerPage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_applied_to_map=self._on_ai_terrain_applied,
                on_open_3d_terrain=lambda: self.switch_page("terrain"),
                on_push_preview_3d=self._on_push_ai_terrain_preview_3d,
            )
            page.reload(force=True)
        elif key == "ui_designer":
            bp_on = is_blueprint_enabled()
            page = QtUIDesignerPage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_jump_to_blueprint_ui_event=self._on_jump_to_blueprint_ui_event if bp_on else None,
                on_saved=self._on_ui_layout_saved if bp_on else None,
            )
            page.reload(force=True)
        elif key == "blueprint" and is_blueprint_enabled():
            from .blueprint_page import QtBlueprintEditorPage

            page = QtBlueprintEditorPage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_jump_to_ui_layout=self._on_jump_to_ui_layout,
                on_jump_to_object=self._on_jump_to_object,
                on_saved=self._on_blueprint_saved,
            )
            page.reload(force=True)
        elif key == "code_structure":
            page = QtCodeStructurePage(
                get_cfg=lambda: self.cfg,
                on_log=self.workbench.log,
                on_jump_to_object=self._on_jump_to_object,
            )
            page.reload(force=True)
        else:
            return self.workbench
        self._pages[key] = page
        self.stack.addWidget(page)
        return page

    def switch_page(self, key: str) -> None:
        self._active_page = key
        for k, b in self._nav_btns.items():
            b.setChecked(k == key)
        page = self._ensure_page(key)
        self.stack.setCurrentWidget(page)
        self.backdrop.set_page(key)

    def _on_project_changed(self) -> None:
        if "unit_timeline" in self._pages:
            self._pages["unit_timeline"].reload(force=True)
        if "render_engine" in self._pages:
            self._pages["render_engine"].reload(force=True)
        if "objects" in self._pages:
            self._pages["objects"].reload(force=True)  # type: ignore[attr-defined]
        if "terrain" in self._pages:
            self._pages["terrain"].reload(force=True)  # type: ignore[attr-defined]
        if "ai_terrain" in self._pages:
            self._pages["ai_terrain"].reload(force=True)  # type: ignore[attr-defined]
        if "ui_designer" in self._pages:
            self._pages["ui_designer"].reload(force=True)  # type: ignore[attr-defined]
        if "blueprint" in self._pages:
            self._pages["blueprint"].reload(force=True)  # type: ignore[attr-defined]
        if "code_structure" in self._pages:
            self._pages["code_structure"].reload(force=True)  # type: ignore[attr-defined]

    def _on_objects_saved(self) -> None:
        if "terrain" in self._pages:
            self._pages["terrain"].sync_object_catalogs()  # type: ignore[attr-defined]
        if "code_structure" in self._pages:
            self._pages["code_structure"].reload(force=True)  # type: ignore[attr-defined]

    def _on_ai_terrain_applied(self) -> None:
        if "terrain" in self._pages:
            self._pages["terrain"].reload(force=True)  # type: ignore[attr-defined]

    def _on_push_ai_terrain_preview_3d(self, compiled: object) -> bool:
        self.switch_page("terrain")
        tp = self._pages.get("terrain")
        if tp is not None and hasattr(tp, "apply_ai_terrain_preview"):
            return bool(tp.apply_ai_terrain_preview(compiled))  # type: ignore[attr-defined]
        return False

    def _on_jump_to_object(self, cat_key: str, obj_id: str) -> None:
        self.switch_page("objects")
        obj_page = self._pages.get("objects")
        if obj_page is not None and hasattr(obj_page, "jump_to_object"):
            obj_page.jump_to_object(cat_key, obj_id)  # type: ignore[attr-defined]

    def _on_jump_to_ui_layout(self, layout_id: str) -> None:
        self.switch_page("ui_designer")
        ui_page = self._pages.get("ui_designer")
        if ui_page is not None and hasattr(ui_page, "open_layout_by_id"):
            ui_page.open_layout_by_id(layout_id)  # type: ignore[attr-defined]

    def _on_jump_to_blueprint_ui_event(self, event_name: str, mode: str) -> None:
        self.switch_page("blueprint")
        bp_page = self._pages.get("blueprint")
        if bp_page is not None and hasattr(bp_page, "jump_to_or_create_ui_event"):
            bp_page.jump_to_or_create_ui_event(event_name, mode)  # type: ignore[attr-defined]

    def _on_ui_layout_saved(self) -> None:
        if "blueprint" in self._pages and hasattr(self._pages["blueprint"], "refresh_ui_catalog"):
            self._pages["blueprint"].refresh_ui_catalog()  # type: ignore[attr-defined]

    def _on_blueprint_saved(self) -> None:
        if "ui_designer" in self._pages and hasattr(self._pages["ui_designer"], "invalidate_project_events_cache"):
            self._pages["ui_designer"].invalidate_project_events_cache()  # type: ignore[attr-defined]

    def _apply_theme_and_backdrop(self) -> None:
        theme_key = self.cfg.theme_palette or "dark"
        qss = build_qss(
            theme_key,
            bg_opacity=float(self.cfg.catgirl_opacity or 0.32),
            show_bg=bool(self.cfg.show_catgirl_bg),
        )
        app = QApplication.instance()
        if app is not None:
            app.setPalette(build_qpalette(theme_key))
            app.setStyleSheet(qss)
        self.backdrop.configure(self.cfg, self._active_page)

    def open_settings(self) -> None:
        dlg = QtSettingsDialog(self, self.cfg, self._on_settings_applied)
        dlg.exec()

    def _on_update_dialog_destroyed(self, *_args) -> None:
        self._update_dialog = None

    def open_update_dialog(self) -> None:
        dlg = getattr(self, "_update_dialog", None)
        if dlg is not None:
            try:
                from shiboken6 import isValid
                if not isValid(dlg):
                    dlg = None
                    self._update_dialog = None
            except Exception:
                pass
        if dlg is None:
            dlg = QtUpdateDialog(self, self.cfg)
            dlg.destroyed.connect(self._on_update_dialog_destroyed)
            self._update_dialog = dlg
        if dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()
            return
        dlg.exec()

    def _on_settings_applied(self) -> None:
        self._apply_theme_and_backdrop()
        self._bind_shortcuts()
        self.workbench.refresh_from_cfg()
        self.workbench._rerender_log()
        if "terrain" in self._pages:
            tp: QtTerrainEditorPage = self._pages["terrain"]  # type: ignore[assignment]
            tp._asset_loader.configure(self.cfg.war3_dir, self.cfg.map_lni_dir, self.cfg.project_path)
            tp.gl_view.update()
        timeline = self._pages.get("unit_timeline")
        if timeline is not None:
            timeline.set_asset_paths(self.cfg.war3_dir, self.cfg.map_lni_dir, self.cfg.project_path)
        if "ui_designer" in self._pages:
            self._pages["ui_designer"].reload(force=True)  # type: ignore[attr-defined]

    # ── 全局可自定义快捷键绑定 ───────────────────────────────────────────────
    def _bind_shortcuts(self) -> None:
        for sc in self._shortcuts:
            sc.setParent(None)
            sc.deleteLater()
        self._shortcuts.clear()

        action_map = {
            "run_single": self.workbench.run_single_test,
            "run_multi": self.workbench.run_multi_test,
            "save_page": self._sc_save,
            "undo": self._sc_undo,
            "redo": self._sc_redo,
            "global_search": self._sc_global_search,
            "clear_log": self.workbench.clear_log,
            "open_settings": self.open_settings,
            "delete_unit": self._sc_delete,
        }
        for key, fn in action_map.items():
            combo = (self.cfg.shortcuts or {}).get(key, DEFAULT_SHORTCUTS.get(key, ""))
            if not combo:
                continue
            sc = QShortcut(QKeySequence(combo), self)
            sc.activated.connect(fn)
            self._shortcuts.append(sc)

    def _sc_save(self) -> None:
        if self._active_page == "unit_timeline":
            self._pages["unit_timeline"].save_now()
            return
        if self._active_page == "render_engine":
            self._pages["render_engine"].save_scene()
        elif self._active_page == "objects" and "objects" in self._pages:
            self._pages["objects"].save_all()  # type: ignore[attr-defined]
        elif self._active_page == "terrain" and "terrain" in self._pages:
            self._pages["terrain"].save_all(silent=False)  # type: ignore[attr-defined]
        elif self._active_page == "ui_designer" and "ui_designer" in self._pages:
            self._pages["ui_designer"].save_now()  # type: ignore[attr-defined]
        elif self._active_page == "ai_terrain" and "ai_terrain" in self._pages:
            self._pages["ai_terrain"].save_now()  # type: ignore[attr-defined]
        elif self._active_page == "blueprint" and "blueprint" in self._pages:
            self._pages["blueprint"].save_now()  # type: ignore[attr-defined]

    def _sc_undo(self) -> None:
        if self._active_page == "unit_timeline":
            self._pages["unit_timeline"].undo()
            return
        if self._active_page in ("objects", "terrain", "render_engine", "ai_terrain", "ui_designer", "blueprint") and self._active_page in self._pages:
            self._pages[self._active_page].undo()  # type: ignore[attr-defined]

    def _sc_redo(self) -> None:
        if self._active_page == "unit_timeline":
            self._pages["unit_timeline"].redo()
            return
        if self._active_page in ("objects", "terrain", "render_engine", "ai_terrain", "ui_designer", "blueprint") and self._active_page in self._pages:
            self._pages[self._active_page].redo()  # type: ignore[attr-defined]

    def _sc_global_search(self) -> None:
        self.switch_page("objects")
        self._pages["objects"].open_global_search()  # type: ignore[attr-defined]

    def _sc_delete(self) -> None:
        if self._active_page == "unit_timeline":
            self._pages["unit_timeline"].delete_selected()
            return
        if self._active_page in ("terrain", "render_engine", "ai_terrain", "ui_designer", "blueprint") and self._active_page in self._pages:
            self._pages[self._active_page].delete_selected()  # type: ignore[attr-defined]

    def closeEvent(self, event) -> None:
        timeline = self._pages.get("unit_timeline")
        if timeline is not None and not timeline.confirm_leave():
            event.ignore()
            return
        if "render_engine" in self._pages:
            if not self._pages["render_engine"].confirm_leave():
                event.ignore()
                return
            self._pages["render_engine"].shutdown()
        if timeline is not None:
            timeline.shutdown()
        composer = self._pages.get("vfx_composer")
        shutdown = getattr(composer, "shutdown", None) or getattr(composer, "cleanup", None)
        if callable(shutdown):
            shutdown()
        timer = getattr(self, "_ext_poll_timer", None)
        if timer is not None:
            timer.stop()
        workbench_timer = getattr(self.workbench, "_ext_poll_timer", None)
        if workbench_timer is not None:
            workbench_timer.stop()
        live_console = getattr(self.workbench, "_live_console", None)
        if live_console is not None:
            try:
                from shiboken6 import isValid
                if isValid(live_console):
                    live_console.close()
            except Exception:
                try:
                    live_console.close()
                except RuntimeError:
                    pass
            self.workbench._live_console = None
        for obj in self._pages.values():
            thread = getattr(obj, "_thread", None)
            if thread is not None and thread.isRunning():
                thread.requestInterruption()
                thread.quit()
                thread.wait(2000)
        if "ui_designer" in self._pages:
            try:
                self._pages["ui_designer"]._live_client.stop()  # type: ignore[attr-defined]
            except Exception:
                pass
        if "terrain" in self._pages:
            try:
                self._pages["terrain"].stop_ai_bridge()  # type: ignore[attr-defined]
            except Exception:
                pass
        if "ai_terrain" in self._pages:
            try:
                self._pages["ai_terrain"].stop_watcher()  # type: ignore[attr-defined]
            except Exception:
                pass
        if "blueprint" in self._pages:
            try:
                self._pages["blueprint"].stop_watcher()  # type: ignore[attr-defined]
            except Exception:
                pass
        super().closeEvent(event)


def launch_qt_gui() -> int:
    fmt = QSurfaceFormat()
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    app = QApplication.instance() or QApplication(sys.argv)
    app.setWindowIcon(get_app_qicon())

    # 加载 Qt 内置简体中文翻译（汉化颜色选择器、文件对话框、标准确认/取消按钮与右键菜单）
    try:
        tr_dir = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        for qm_name in ("qtbase_zh_CN", "qt_zh_CN"):
            tr = QTranslator(app)
            if tr.load(qm_name, tr_dir):
                app.installTranslator(tr)
                break
    except Exception:
        pass

    cfg = load_config()
    win = War3PyMainWindow(cfg)
    win.show()
    return app.exec()
