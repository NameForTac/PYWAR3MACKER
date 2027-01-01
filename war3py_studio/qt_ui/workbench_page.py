"""Qt6 原生项目工作台页面（项目管理、一键测试/多人联机、Lni 转换、打包发布与流式日志）。"""

from __future__ import annotations

import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, List, Mapping, Optional, Tuple

from PySide6.QtCore import Qt, QTimer, Signal, QObject, QRunnable, QThreadPool
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QProgressBar,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .. import checker, runner
from ..config import StudioConfig, save_config, scan_project_maps
from ..path_sync import sync_all_paths
from .live_console_dialog import QtLiveConsoleDialog


def bake_report(result, scanned):
    raw = result["uncompressed_rgba_bytes"]
    size = result["dds_bytes"]
    saving = f"{100*(1-size/raw):.1f}%" if raw else "无新增有效产物"
    errors = result.get("invalid_dds", [])
    state = "完成" if not result["exit_code"] and not errors else "存在错误"
    return (f"烘焙{state}（退出码 {result['exit_code']}）\n"
            f"扫描到 {scanned} 个 DDS，本次新增或更新 {result['baked_count']} 个有效 DDS\n"
            f"本次 RGBA 显存估算 {raw/1048576:.2f} MiB → DDS 文件 {size/1048576:.2f} MiB\n"
            f"预计显存节省 {saving}（按文件大小估算）\n"
            + "\n".join(errors[:20]) + "\n" + result.get("log_summary", ""))


class _BakeSignals(QObject):
    done = Signal(str)


class _BakeTask(QRunnable):
    _running = set()
    _lock = threading.Lock()

    def __init__(self, assets, options):
        super().__init__()
        self.assets = assets
        self.options = options
        self.signals = _BakeSignals()

    def run(self):
        with self._lock:
            if self.assets in self._running:
                self.signals.done.emit("该项目已有烘焙任务正在运行。")
                return
            self._running.add(self.assets)
        try:
            from ..core.bc_texture_baker import bake_project_textures
            result = bake_project_textures(self.assets, **self.options)
            scanned = sum(p.is_file() for p in self.assets.rglob("*") if p.suffix.lower() == ".dds")
            report = bake_report(result, scanned)
        except Exception as exc:
            report = f"烘焙失败：{exc}"
        finally:
            with self._lock:
                self._running.discard(self.assets)
        self.signals.done.emit(report)


class BcBakeDialog(QDialog):
    def __init__(self, project_dir, parent=None):
        super().__init__(parent)
        self.assets = Path(project_dir) / "assets"
        self.setWindowTitle("⚡ 烘焙 BC7/BC5/BC4 纹理")
        self.resize(490, 360)
        form = QFormLayout(self)
        form.addRow(QLabel(str(self.assets)))
        self.dim = QSpinBox(minimum=1, maximum=16384, value=1024)
        self.threads = QSpinBox(minimum=0, maximum=1024)
        self.skip = QCheckBox("跳过已有 DDS", checked=True)
        form.addRow("最大边长", self.dim)
        form.addRow("线程数（0 自动）", self.threads)
        form.addRow(self.skip)
        self.start = QPushButton("开始烘焙")
        self.start.clicked.connect(self.bake)
        self.progress = QProgressBar()
        self.progress.hide()
        self.report = QPlainTextEdit(readOnly=True)
        for item in (self.start, self.progress, self.report):
            form.addRow(item)

    def bake(self):
        task = _BakeTask(self.assets, dict(max_dim=self.dim.value(), threads=self.threads.value(),
                                            skip_existing=self.skip.isChecked()))
        task.signals.done.connect(self.finished_report, Qt.QueuedConnection)
        self.start.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.report.setPlainText("正在烘焙，关闭窗口后任务仍会继续。")
        # The application pool owns the job even if the dialog is destroyed.
        QThreadPool.globalInstance().start(task)

    def finished_report(self, report):
        self.start.setEnabled(True)
        self.progress.hide()
        self.report.setPlainText(report)


def show_bc_bake(parent, project_dir):
    if not project_dir or not Path(project_dir).is_dir():
        QMessageBox.warning(parent, "纹理烘焙", "请先选择有效项目")
        return
    dialog = BcBakeDialog(project_dir, parent)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    dialog.open()


class ReleaseWizardDialog(QDialog):
    progress = Signal(str, str, float)
    finished_report = Signal(str)

    def __init__(self, project_dir, parent=None, map_name=""):
        super().__init__(parent)
        self.setWindowTitle("一键发布向导")
        self.resize(630, 520)
        self.root = Path(project_dir)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"目标项目 · {self.root}"))
        self.audit = QCheckBox("健康与联机同步体检")
        self.sdk = QCheckBox("Runtime SDK 校验")
        self.pack = QCheckBox("生成 Release 地图")
        self.bc = QCheckBox("自动增量烘焙 .dds 并跳过冗余原 PNG (--bc-replace-source)")
        for option in (self.audit, self.sdk, self.pack, self.bc):
            option.setChecked(True)
            layout.addWidget(option)
        self.output = QLineEdit(f"dist/maps/{map_name}.w3x" if map_name else "")
        self.output.setPlaceholderText("项目内输出路径，留空自动选择唯一地图")
        layout.addWidget(self.output)
        self.pack.toggled.connect(self.bc.setEnabled)
        self.pack.toggled.connect(self.output.setEnabled)
        self.bar = QProgressBar()
        layout.addWidget(self.bar)
        self.report = QPlainTextEdit()
        self.report.setReadOnly(True)
        layout.addWidget(self.report)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.start = QPushButton("开始执行")
        self.copy = QPushButton("复制 Markdown")
        self.save = QPushButton("保存摘要")
        for button in (self.start, self.copy, self.save):
            row.addWidget(button)
        self.copy.setEnabled(False)
        self.save.setEnabled(False)
        self.start.clicked.connect(self._start)
        self.copy.clicked.connect(lambda: QApplication.clipboard().setText(self.report.toPlainText()))
        self.save.clicked.connect(self._save)
        self.progress.connect(self._progress)
        self.finished_report.connect(self._finish)

    def reject(self):
        if self.start.isEnabled():
            super().reject()

    def _start(self):
        from ..core.release_wizard import run_release_pipeline
        options = dict(run_audit=self.audit.isChecked(), verify_sdk=self.sdk.isChecked(),
                       pack_map=self.pack.isChecked(), bc_replace_source=self.bc.isChecked(),
                       output_path=self.output.text().strip() or None)
        for widget in (self.start, self.copy, self.save, self.audit, self.sdk, self.bc, self.pack, self.output):
            widget.setEnabled(False)
        self.report.clear()
        self.bar.setValue(0)

        def execute():
            try:
                result = run_release_pipeline(self.root, progress_cb=self.progress.emit, **options)
                text = result["markdown_summary"]
            except Exception as exc:
                text = f"发布失败：{exc}"
            self.finished_report.emit(text)

        QThreadPool.globalInstance().start(execute)

    def _progress(self, stage, summary, fraction):
        self.bar.setValue(round(fraction * 100))
        self.report.appendPlainText(f"{stage} · {summary}")

    def _finish(self, text):
        self.report.setPlainText(text)
        for widget in (self.start, self.copy, self.save, self.audit, self.sdk, self.pack):
            widget.setEnabled(True)
        self.bc.setEnabled(self.pack.isChecked())
        self.output.setEnabled(self.pack.isChecked())

    def _save(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存摘要", "release.md", "Markdown (*.md)")
        if path:
            try:
                Path(path).write_text(self.report.toPlainText(), encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(self, "保存失败", str(exc))


def _send_reload(client, modules, call_hook, port):
    packet = dict(type="hot_reload_modules", modules=modules, call_hook=call_hook)
    if client is None:
        from ..mcp_server import _exchange
        return _exchange({"port": port}, packet, "hot_reload_ack")
    method = getattr(client, "send_hot_reload_modules", None)
    return method(modules, call_hook=call_hook) if callable(method) else client.send(packet)


class QtWorkbenchPage(QWidget):
    reload_status = Signal(str)
    sig_log = Signal(str, str)
    sig_busy = Signal(bool, str)
    sig_refresh_needed = Signal()
    _project_changed_sig = Signal()

    def __init__(
        self,
        get_cfg: Callable[[], StudioConfig],
        on_project_changed: Callable[[], None],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.get_cfg = get_cfg
        self.on_project_changed = on_project_changed
        self._busy = False
        self._log_buffer: List[Tuple[str, str, str]] = []  # (ts, level, msg)
        self._live_console: Optional[QtLiveConsoleDialog] = None
        self._env_snapshot: Tuple[Tuple[str, ...], Tuple[Tuple[str, int, int], ...]] = ((), ())

        self.sig_log.connect(self._append_log_ui)
        self.sig_busy.connect(self._set_busy_ui)
        self.sig_refresh_needed.connect(self.refresh_from_cfg)
        self._project_changed_sig.connect(self.on_project_changed, Qt.ConnectionType.QueuedConnection)

        self._build_ui()
        self.refresh_from_cfg()

        self._ext_poll_timer = QTimer(self)
        self._ext_poll_timer.setInterval(2000)
        self._ext_poll_timer.timeout.connect(self._poll_external_changes)
        self._ext_poll_timer.start()

    def log(self, level: str, msg: str) -> None:
        self.sig_log.emit(level, msg)

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        # ── 1. 项目与地图选择卡片 ─────────────────────────────────────────────
        proj_card = QFrame()
        proj_card.setObjectName("Card")
        pl = QVBoxLayout(proj_card)
        pl.setContentsMargins(14, 12, 14, 12)
        pl.setSpacing(8)

        row1 = QHBoxLayout()
        lbl_p = QLabel("当前项目:")
        lbl_p.setObjectName("SectionTitle")
        self.cmb_project = QComboBox()
        self.cmb_project.setEditable(False)
        self.cmb_project.setMinimumWidth(260)
        self.cmb_project.currentIndexChanged.connect(self._on_project_combo_changed)

        btn_browse = QPushButton("📂 选择目录")
        btn_browse.clicked.connect(self._on_browse_project)
        btn_new = QPushButton("✨ 新建项目")
        btn_new.setProperty("accent", "purple")
        btn_new.clicked.connect(self._on_init_project)

        lbl_m = QLabel("  当前地图:")
        lbl_m.setObjectName("SectionTitle")
        self.cmb_map = QComboBox()
        self.cmb_map.setMinimumWidth(150)
        self.cmb_map.currentTextChanged.connect(self._on_map_changed)
        self.cmb_map.activated.connect(lambda _idx: self._on_map_changed(self.cmb_map.currentText()))

        row1.addWidget(lbl_p)
        row1.addWidget(self.cmb_project, 2)
        row1.addWidget(btn_browse)
        row1.addWidget(btn_new)
        row1.addWidget(lbl_m)
        row1.addWidget(self.cmb_map, 1)
        pl.addLayout(row1)

        # 环境状态指示灯行
        row2 = QHBoxLayout()
        self.lbl_lamp_map = QLabel("● 地图: 检测中")
        self.lbl_lamp_war3 = QLabel("● 魔兽目录: 检测中")
        self.lbl_lamp_py32 = QLabel("● Python32: 检测中")
        self.lbl_lamp_kkwe = QLabel("● KKWE: 检测中")
        self.lbl_lamp_sdk = QLabel("● 引擎库: 检测中")
        for lbl in (self.lbl_lamp_map, self.lbl_lamp_war3, self.lbl_lamp_py32,
                    self.lbl_lamp_kkwe, self.lbl_lamp_sdk):
            row2.addWidget(lbl)
            row2.addSpacing(12)
        row2.addStretch(1)
        self.lbl_status = QLabel("就绪")
        self.lbl_status.setObjectName("Muted")
        row2.addWidget(self.lbl_status)
        pl.addLayout(row2)
        root.addWidget(proj_card)

        # ── 2. 核心工作流操作卡 ───────────────────────────────────────────────
        act_card = QFrame()
        act_card.setObjectName("Card")
        al = QVBoxLayout(act_card)
        al.setContentsMargins(14, 12, 14, 12)
        al.setSpacing(10)

        # 主操作行
        r_main = QHBoxLayout()
        r_main.setSpacing(8)
        self.btn_run_single = QPushButton("▶ 单人启动测试 (F5)")
        self.btn_run_single.setProperty("accent", "green")
        self.btn_run_single.setMinimumHeight(36)
        self.btn_run_single.clicked.connect(self.run_single_test)

        self.btn_run_multi = QPushButton("👥 本机多人测试 (Shift+F5)")
        self.btn_run_multi.setProperty("accent", "primary")
        self.btn_run_multi.setMinimumHeight(36)
        self.btn_run_multi.clicked.connect(self.run_multi_test)

        self.cmb_players = QComboBox()
        self.cmb_players.setFixedWidth(78)
        self.cmb_players.setMinimumHeight(36)
        self.cmb_players.setToolTip("本机联机测试人数（上限自动读取当前地图最大玩家数）")
        for n_p in range(2, 13):
            self.cmb_players.addItem(f"{n_p} 人", n_p)
        self.cmb_players.currentIndexChanged.connect(self._on_switch_changed)

        self.btn_pack = QPushButton("📦 打包发布地图")
        self.btn_pack.setProperty("accent", "amber")
        self.btn_pack.setMinimumHeight(36)
        self.btn_pack.clicked.connect(self._on_release)

        self.btn_kill = QPushButton("⛔ 结束魔兽")
        self.btn_kill.setProperty("accent", "red")
        self.btn_kill.setMinimumHeight(36)
        self.btn_kill.clicked.connect(self._on_kill_war3)

        r_main.addWidget(self.btn_run_single, 2)
        r_main.addWidget(self.btn_run_multi, 2)
        r_main.addWidget(self.cmb_players)
        r_main.addWidget(self.btn_pack, 2)
        r_main.addWidget(self.btn_kill, 1)
        al.addLayout(r_main)

        # 辅助工具网格（2 排 × 4 列严格对齐：第 1 排地图核心，第 2 排高频开发 + 更多维护工具菜单）
        grid = QGridLayout()
        grid.setSpacing(8)
        primary_tools = [
            ("🗺 地图属性", "编辑地图名称、版本号、载入图、迷雾环境、12 玩家与队伍设置", self._on_open_map_properties),
            ("📂 解包地图 (JSON)", "使用 w3pack 将 .w3x 高速解包为 map/ + objects/*.json 工程", lambda: self.convert_map("lni")),
            ("⚡ 增量打包 (.w3x)", "使用 w3pack 增量打包为 1.27a .w3x（兼容 KKWE / 独立 1.27a）", lambda: self.convert_map("obj")),
            ("🔄 同步引擎库", "将当前 32 位 runtime_sdk 的存根、mmr_render 与自举文件同步到项目", self._on_sync_project_sdk),
            ("💻 VSCode 打开", "在 VS Code 中打开当前项目目录", self._on_open_vscode),
            ("🖥 实时调试终端", "打开游戏内 Python 实时日志与性能遥测终端", self.open_live_console),
            ("📁 打开项目目录", "在文件资源管理器中打开当前项目文件夹", self._on_open_project_dir),
        ]
        for idx, (text, tip, cb) in enumerate(primary_tools):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setMinimumHeight(32)
            btn.clicked.connect(cb)
            grid.addWidget(btn, idx // 4, idx % 4)

        self.btn_more_tools = QPushButton("🛠 更多工具")
        self.btn_more_tools.setToolTip("同步配表/美术资源、同步项目路径与环境体检")
        self.btn_more_tools.setMinimumHeight(32)
        more_menu = QMenu(self.btn_more_tools)
        more_menu.addAction("地图发布体检台", self.open_map_health)
        more_menu.addAction("联机 Desync 对比", self.open_desync_diff)
        more_menu.addAction("⚡ 一键烘焙 BC7/BC5/BC4 纹理",
                            lambda: show_bc_bake(self, self.get_cfg().project_dir))
        more_menu.addAction("🧹 清理无源孤儿 .dds 缓存", self._prune_bc_cache)
        self.bc_replace = more_menu.addAction("打包时自动烘焙 .dds 并跳过冗余原 PNG (--bc-replace-source)")
        self.bc_replace.setCheckable(True)
        more_menu.addAction("🔄 同步引擎库到当前项目 (SDK / Stubs / 自举)", self._on_sync_project_sdk)
        more_menu.addSeparator()
        more_menu.addAction("🔄 解析配表 (tables → src/data)", self._on_parse_tables)
        more_menu.addAction("🖼 同步美术资源 (assets → resource)", self._on_sync_assets)
        more_menu.addAction("🧭 同步项目路径", self._on_sync_paths)
        more_menu.addSeparator()
        more_menu.addAction("🧪 环境体检", self._on_env_check)
        self.btn_more_tools.setMenu(more_menu)
        grid.addWidget(self.btn_more_tools, 1, 3)

        self.btn_hot_reload = QPushButton("⚡ 局内热重载 (Ctrl+Shift+R)")
        self.btn_release_wizard = QPushButton("🚀 一键发布向导")
        grid.addWidget(self.btn_hot_reload, 2, 0, 1, 2)
        grid.addWidget(self.btn_release_wizard, 2, 2, 1, 2)
        self.btn_hot_reload.clicked.connect(self._hot_reload)
        self.btn_release_wizard.clicked.connect(self._release_wizard)
        self.reload_shortcut = QShortcut(QKeySequence("Ctrl+Shift+R"), self)
        self.reload_shortcut.activated.connect(self.btn_hot_reload.click)
        self.reload_status.connect(self.lbl_status.setText)

        for col in range(4):
            grid.setColumnStretch(col, 1)
        al.addLayout(grid)

        # 运行选项开关
        sw_row = QHBoxLayout()
        self.chk_test = QCheckBox("启用测试模式 (enable_test)")
        self.chk_debug = QCheckBox("启用调试模式 (enable_debug)")
        self.chk_debug.setToolTip(
            "开启 debugpy (127.0.0.1:5679) 非阻塞远程调试监听，不阻塞游戏启动；"
            "可随时在 VSCode 按 F5 附加断点（如需开局阻塞等待断点，可设置环境变量 MMR_DEBUGPY_WAIT=1）"
        )
        self.chk_auto_obj = QCheckBox("启动前自动增量打包地图")
        self.chk_live_console = QCheckBox("启动时自动打开实时控制台")
        self.chk_auto_bc_slim = QCheckBox("打包自动烘焙 .dds 并跳过冗余原 PNG")
        self.chk_auto_bc_slim.setToolTip(
            "仅补烘缺失、损坏或源图已改动的贴图。自动保护 ui/、CommandButtons、"
            "d4_world_splat.png、war3map* 和载入图。kk_platform 零 PE 包自动跳过并保留原图。"
        )
        self.bc_replace.toggled.connect(self.chk_auto_bc_slim.setChecked)
        for chk in (self.chk_test, self.chk_debug, self.chk_auto_obj, self.chk_live_console,
                    self.chk_auto_bc_slim):
            chk.toggled.connect(self._on_switch_changed)
            sw_row.addWidget(chk)
        sw_row.addStretch(1)
        al.addLayout(sw_row)

        root.addWidget(act_card)

        # ── 3. 实时流式执行日志卡 ─────────────────────────────────────────────
        log_card = QFrame()
        log_card.setObjectName("Card")
        ll = QVBoxLayout(log_card)
        ll.setContentsMargins(14, 10, 14, 12)
        ll.setSpacing(6)

        lh = QHBoxLayout()
        lbl_lt = QLabel("📋 实时执行日志")
        lbl_lt.setObjectName("SectionTitle")
        self.cmb_log_level = QComboBox()
        self.cmb_log_level.addItems(["全部", "OK", "INFO", "WARN", "ERROR"])
        self.cmb_log_level.currentTextChanged.connect(self._rerender_log)
        self.ed_log_filter = QLineEdit()
        self.ed_log_filter.setPlaceholderText("过滤日志关键词...")
        self.ed_log_filter.setMaximumWidth(220)
        self.ed_log_filter.textChanged.connect(self._rerender_log)
        btn_copy = QPushButton("复制日志")
        btn_copy.clicked.connect(self._copy_log)
        btn_clear = QPushButton("清空 (Ctrl+L)")
        btn_clear.clicked.connect(self.clear_log)

        lh.addWidget(lbl_lt)
        lh.addStretch(1)
        lh.addWidget(QLabel("级别:"))
        lh.addWidget(self.cmb_log_level)
        lh.addWidget(self.ed_log_filter)
        lh.addWidget(btn_copy)
        lh.addWidget(btn_clear)
        ll.addLayout(lh)

        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(4000)
        self.txt_log.setFont(QFont("Consolas", 10))
        ll.addWidget(self.txt_log, 1)

        root.addWidget(log_card, 1)

    # ── 配置同步与刷新 ───────────────────────────────────────────────────────
    def refresh_from_cfg(self) -> None:
        cfg = self.get_cfg()
        self.cmb_project.blockSignals(True)
        self.cmb_project.clear()
        projs = list(cfg.recent_projects or [])
        if cfg.project_dir and cfg.project_dir not in projs:
            projs.insert(0, cfg.project_dir)
        for p in projs:
            self.cmb_project.addItem(p)
        if cfg.project_dir:
            idx = self.cmb_project.findText(cfg.project_dir)
            if idx >= 0:
                self.cmb_project.setCurrentIndex(idx)
        self.cmb_project.blockSignals(False)

        self.cmb_map.blockSignals(True)
        self.cmb_map.clear()
        maps = scan_project_maps(cfg.project_path) if cfg.project_dir else []
        if not (cfg.map_name or "").strip() and maps:
            cfg.map_name = maps[0]
            cfg.record_recent_project(cfg.project_dir, cfg.map_name)
            save_config(cfg)
        elif cfg.map_name and cfg.map_name not in maps:
            maps.insert(0, cfg.map_name)
        self.cmb_map.addItems(maps)
        if cfg.map_name:
            self.cmb_map.setCurrentText(cfg.map_name)
        self.cmb_map.blockSignals(False)

        bc_enabled = cfg.auto_bc_bake_on_pack and cfg.bc_replace_source_on_pack
        for w, val in (
            (self.chk_auto_bc_slim, bc_enabled),
            (self.bc_replace, bc_enabled),
            (self.chk_test, cfg.enable_test),
            (self.chk_debug, cfg.enable_debug),
            (self.chk_auto_obj, cfg.auto_obj_before_run),
            (self.chk_live_console, cfg.auto_open_live_console),
        ):
            w.blockSignals(True)
            w.setChecked(bool(val))
            w.blockSignals(False)

        max_p = self._detect_map_max_players(cfg)
        want_p = max(2, min(max_p, int(cfg.multiplayer_count or 2)))
        self.cmb_players.blockSignals(True)
        self.cmb_players.clear()
        for n_p in range(2, max_p + 1):
            self.cmb_players.addItem(f"{n_p} 人", n_p)
        idx_p = self.cmb_players.findData(want_p)
        self.cmb_players.setCurrentIndex(idx_p if idx_p >= 0 else 0)
        self.cmb_players.setToolTip(f"本机联机测试人数（当前地图最大玩家数：{max_p} 人）")
        self.cmb_players.blockSignals(False)

        self._refresh_lamps()
        self._refresh_sdk_lamp(cfg)
        self._env_snapshot = self._compute_env_snapshot()

    def _compute_env_snapshot(self) -> Tuple[Tuple[str, ...], Tuple[Tuple[str, int, int], ...]]:
        cfg = self.get_cfg()
        if not cfg.project_dir or not cfg.project_path.is_dir():
            return ((), ())
        maps = tuple(scan_project_maps(cfg.project_path))
        file_states: List[Tuple[str, int, int]] = []
        if cfg.map_name:
            for fp in (
                cfg.map_w3x_path,
                cfg.map_lni_dir / "map" / "war3map.w3e",
                cfg.map_lni_dir / "map" / "war3map.w3i",
            ):
                try:
                    if fp.is_file():
                        st = fp.stat()
                        file_states.append((str(fp), st.st_mtime_ns, st.st_size))
                    else:
                        file_states.append((str(fp), -1, -1))
                except OSError:
                    file_states.append((str(fp), -1, -1))
        return (maps, tuple(file_states))

    def _poll_external_changes(self) -> None:
        if not self.isVisible() or self._busy:
            return
        self._check_external_changes()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._busy:
            self._check_external_changes()

    def _check_external_changes(self) -> bool:
        """监听 dist/maps 地图增删及 war3map.w3e / war3map.w3i 变更，自动刷新地图列表、状态灯与联机人数上限。"""
        cur = self._compute_env_snapshot()
        if cur == self._env_snapshot:
            return False
        self._env_snapshot = cur
        self.refresh_from_cfg()
        return True

    def _refresh_sdk_lamp(self, cfg: StudioConfig) -> None:
        try:
            summary = getattr(cfg, "runtime_sdk_manifest", None)
            if callable(summary):
                summary = summary()
            if not summary or isinstance(summary, (str, Path)):
                try:
                    from ..runtime_sdk_manifest import read_sdk_summary
                except ImportError:
                    from ..core.runtime_sdk_manifest import read_sdk_summary

                sdk = (getattr(cfg, "runtime_sdk_path", None) or getattr(cfg, "runtime_sdk_dir", None)
                       or getattr(cfg, "runtime_sdk", None))
                if not sdk:
                    sdk = Path(summary).parent if summary else Path(cfg.tools_path) / "runtime_sdk"
                summary = read_sdk_summary(Path(sdk))

            def field(name, default=None):
                if isinstance(summary, Mapping):
                    return summary.get(name, default)
                return getattr(summary, name, default)

            version = str(field("version") or field("engine_sdk_version") or field("sdk_version") or "")
            version = version.strip().lstrip("vV")
            digest = str(field("engine_dll_sha256") or field("sha256")
                         or field("engine_sdk_sha256") or field("sdk_sha256") or "")
            digest = digest.strip().lower()
            errors = field("errors")
            if errors:
                raise ValueError("；".join(map(str, errors)) if isinstance(errors, (list, tuple)) else str(errors))
            checks = ("ok", "valid", "verified", "exists", "sha256_ok")
            if (not version or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
                    or not all(field(k, True) for k in checks)):
                raise ValueError(field("error") or "引擎库版本或校验信息无效")
        except Exception as exc:
            self.lbl_lamp_sdk.setToolTip(str(exc))
            self._set_lamp(self.lbl_lamp_sdk, "● 引擎库: 缺失或校验失败", "#EF4444")
            return

        self.lbl_lamp_sdk.setToolTip(f"SHA-256: {digest}")
        label = f"● 引擎库: v{version}"
        if cfg.project_dir:
            try:
                from ..project_meta import load_project_meta

                meta = load_project_meta(Path(cfg.project_dir))
                synced = (meta.engine_sdk_version.strip().lstrip("vV") == version
                          and meta.engine_sdk_sha256.strip().lower() == digest)
            except (ImportError, OSError, ValueError, AttributeError, TypeError):
                synced = False
            if not synced:
                self._set_lamp(self.lbl_lamp_sdk, label + " (待同步到项目)", "#F59E0B")
                return
            label += " (已同步)"
        self._set_lamp(self.lbl_lamp_sdk, label, "#10B981")

    def _refresh_lamps(self) -> None:
        cfg = self.get_cfg()
        has_lni = (cfg.map_lni_dir / "map" / "war3map.w3e").is_file() if cfg.project_dir and cfg.map_name else False
        has_w3x = cfg.map_w3x_path.is_file() if cfg.project_dir and cfg.map_name else False
        if has_lni:
            self._set_lamp(self.lbl_lamp_map, "● 地图: JSON 就绪", "#10B981")
        elif has_w3x:
            self._set_lamp(self.lbl_lamp_map, "● 地图: 仅 w3x (可解包)", "#F59E0B")
        else:
            self._set_lamp(self.lbl_lamp_map, "● 地图: 未找到", "#EF4444")

        war3_ok = bool(cfg.war3_dir and Path(cfg.war3_dir).is_dir())
        self._set_lamp(self.lbl_lamp_war3, "● 魔兽目录: 正常" if war3_ok else "● 魔兽目录: 未配置", "#10B981" if war3_ok else "#EF4444")

        py32_ok = bool(cfg.python32_dir and (Path(cfg.python32_dir) / "python.exe").is_file())
        self._set_lamp(self.lbl_lamp_py32, "● Python32: 正常" if py32_ok else "● Python32: 未配置", "#10B981" if py32_ok else "#F59E0B")

        kkwe_ok = bool(cfg.kkwe_dir and (Path(cfg.kkwe_dir) / "KKWE.exe").is_file())
        self._set_lamp(self.lbl_lamp_kkwe, "● KKWE: 正常" if kkwe_ok else "● KKWE: 未配置", "#10B981" if kkwe_ok else "#F59E0B")

    @staticmethod
    def _set_lamp(lbl: QLabel, text: str, color: str) -> None:
        lbl.setText(text)
        lbl.setStyleSheet(f"color: {color}; font-weight: 700;")

    def _on_project_combo_changed(self, _idx: int) -> None:
        p = self.cmb_project.currentText().strip()
        if not p:
            return
        cfg = self.get_cfg()
        if p == cfg.project_dir:
            return
        cfg.project_dir = p
        rem = cfg.get_remembered_map(p)
        maps = scan_project_maps(Path(p))
        cfg.map_name = rem if (rem and rem in maps) else (maps[0] if maps else (rem or cfg.map_name))
        cfg.record_recent_project(p, cfg.map_name)
        save_config(cfg)
        self.refresh_from_cfg()
        self.on_project_changed()

    def _on_map_changed(self, name: str) -> None:
        name = name.strip()
        if not name:
            return
        cfg = self.get_cfg()
        if name == cfg.map_name:
            return
        cfg.map_name = name
        cfg.record_recent_project(cfg.project_dir, name)
        save_config(cfg)
        self._refresh_lamps()
        self._env_snapshot = self._compute_env_snapshot()
        self.on_project_changed()

    def _on_switch_changed(self, *_args) -> None:
        cfg = self.get_cfg()
        cfg.enable_test = self.chk_test.isChecked()
        cfg.enable_debug = self.chk_debug.isChecked()
        cfg.auto_obj_before_run = self.chk_auto_obj.isChecked()
        if self.sender() is self.chk_auto_bc_slim:
            enabled = self.chk_auto_bc_slim.isChecked()
            blocked = self.bc_replace.blockSignals(True)
            self.bc_replace.setChecked(enabled)
            self.bc_replace.blockSignals(blocked)
            cfg.auto_bc_bake_on_pack = cfg.bc_replace_source_on_pack = enabled
        cfg.auto_open_live_console = self.chk_live_console.isChecked()
        cfg.multiplayer_count = int(self.cmb_players.currentData() or 2)
        save_config(cfg)

    def _on_browse_project(self) -> None:
        cfg = self.get_cfg()
        d = QFileDialog.getExistingDirectory(self, "选择 War3Py 项目根目录", cfg.project_dir or "")
        if d:
            cfg.project_dir = d
            rem = cfg.get_remembered_map(d)
            maps = scan_project_maps(Path(d))
            cfg.map_name = rem if (rem and rem in maps) else (maps[0] if maps else (rem or ""))
            cfg.record_recent_project(d, cfg.map_name)
            save_config(cfg)
            self.refresh_from_cfg()
            self.on_project_changed()

    # ── 后台任务封装 ─────────────────────────────────────────────────────────
    def _set_busy_ui(self, busy: bool, text: str) -> None:
        self._busy = busy
        self.lbl_status.setText(text or ("执行中..." if busy else "就绪"))
        for b in (self.btn_run_single, self.btn_run_multi, self.btn_pack,
                  self.btn_hot_reload, self.btn_release_wizard):
            b.setEnabled(not busy)

    def _run_bg(self, title: str, fn: Callable[[], None]) -> None:
        if self._busy:
            self.log("WARN", "已有后台任务正在执行，请稍候...")
            return
        self.sig_busy.emit(True, f"正在执行: {title}")
        self.log("INFO", f"━━ 开始：{title} ━━")

        def _worker() -> None:
            try:
                fn()
            except Exception as exc:
                self.log("ERROR", f"{title} 发生异常: {exc}")
            finally:
                self.sig_busy.emit(False, "就绪")
                self.sig_refresh_needed.emit()

        threading.Thread(target=_worker, daemon=True).start()

    # ── 业务动作 ─────────────────────────────────────────────────────────────
    def _on_live_console_destroyed(self, *_args: Any) -> None:
        self._live_console = None

    def open_live_console(self) -> None:
        cfg = self.get_cfg()
        dlg = self._live_console
        if dlg is not None:
            try:
                from shiboken6 import isValid
                if not isValid(dlg):
                    dlg = None
                    self._live_console = None
            except Exception:
                pass
        if dlg is not None and dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()
            return
        self._live_console = QtLiveConsoleDialog(
            self,
            port=int(cfg.debug_bridge_port or 15679),
            on_parse_tables=self._on_parse_tables,
        )
        self._live_console.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._live_console.destroyed.connect(self._on_live_console_destroyed)
        self._live_console.show()

    def _prune_bc_cache(self):
        from war3py_studio.core.bc_texture_baker import prune_orphan_baked_dds

        cfg = self.get_cfg()
        title = "清理无源孤儿 .dds 缓存"
        if not cfg.project_dir or not (cfg.project_path / "assets").is_dir():
            QMessageBox.warning(self, title, "请先选择包含 assets 的有效项目")
            return
        manifest = cfg.w3pack_cache_dir / "bc_bake_manifest.json"
        if not manifest.is_file():
            QMessageBox.information(self, title, "尚无自动烘焙清单，未删除任何文件。")
            return
        try:
            resource = cfg.map_lni_dir / "resource" if cfg.map_name else None
            result = prune_orphan_baked_dds(cfg.project_path / "assets", manifest,
                                            resource_dir=resource)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, title, str(exc))
            return
        QMessageBox.information(self, title, f"已清理 {result['removed_count']} 个文件，"
                                f"释放 {result['freed_bytes'] / 1048576:.2f} MiB。")

    def _release_wizard(self):
        cfg = self.get_cfg()
        if not cfg.project_dir or not Path(cfg.project_dir).is_dir():
            QMessageBox.warning(self, "一键发布向导", "请先选择有效项目")
            return
        dialog = ReleaseWizardDialog(cfg.project_dir, self, cfg.map_name)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def _hot_reload(self):
        from ..core.release_wizard import discover_reloadable_modules, valid_module
        cfg = self.get_cfg()
        if not cfg.project_dir or not Path(cfg.project_dir).is_dir():
            QMessageBox.warning(self, "局内热重载", "请先选择有效项目")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("局内热重载")
        dialog.resize(440, 420)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("选择近期修改的模块（最新在前）"))
        choices = QListWidget()
        for name in discover_reloadable_modules(cfg.project_dir):
            QListWidgetItem(name, choices).setCheckState(Qt.Unchecked)
        layout.addWidget(choices)
        manual = QLineEdit()
        manual.setPlaceholderText("补充点分模块名，用逗号分隔")
        layout.addWidget(manual)
        hook = QCheckBox("触发 on_hot_reload 钩子")
        hook.setChecked(True)
        layout.addWidget(hook)
        submit = QPushButton("发送重载请求")
        layout.addWidget(submit)
        submit.clicked.connect(dialog.accept)
        if not dialog.exec():
            dialog.deleteLater()
            return
        selected = [choices.item(i).text() for i in range(choices.count())
                    if choices.item(i).checkState() == Qt.Checked]
        selected.extend(s.strip() for s in manual.text().split(",") if s.strip())
        modules = list(dict.fromkeys(selected))
        call_hook = hook.isChecked()
        dialog.deleteLater()
        if not modules or not all(map(valid_module, modules)):
            QMessageBox.warning(self, "局内热重载", "请至少选择或输入一个有效模块，检查点分名称")
            return
        client = next((obj for owner in (self._live_console, self, self.window())
                       for key in ("bridge_client", "_bridge_client", "client", "_client", "bridge", "_bridge")
                       if (obj := getattr(owner, key, None)) is not None
                       and (hasattr(obj, "send_hot_reload_modules") or hasattr(obj, "send"))), None)
        port = int(cfg.debug_bridge_port or 15679)
        self.lbl_status.setText("正在发送热重载请求…")

        def send():
            import time
            start = time.perf_counter()
            try:
                ack = _send_reload(client, modules, call_hook, port)
                elapsed = round((time.perf_counter() - start) * 1000, 1)
                if isinstance(ack, dict):
                    count = ack.get("reloaded", [])
                    count = len(count) if isinstance(count, list) else count
                    status = f"重载 {count} 个模块 · {ack.get('elapsed_ms', elapsed)} ms"
                    if ack.get("errors") or ack.get("error") or ack.get("ok") is False:
                        status += f" · {ack.get('errors') or ack.get('error') or '失败'}"
                elif ack is False:
                    status = "热重载请求发送失败"
                else:
                    status = f"已请求重载 {len(modules)} 个模块 · 发送耗时 {elapsed} ms，尚未确认"
            except Exception as exc:
                status = f"热重载失败：{exc}"
            self.reload_status.emit(status)

        if isinstance(client, QObject):
            send()
        else:
            QThreadPool.globalInstance().start(send)

    def open_map_health(self) -> None:
        from .map_health_dialog import MapHealthDialog
        project = self.get_cfg().project_dir
        if not project or not Path(project).is_dir():
            QMessageBox.warning(self, "地图发布体检台", "请先选择有效项目")
            return
        dialog = MapHealthDialog(project, self, bake=show_bc_bake)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dialog.open()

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
            cfg = self.get_cfg()
            if Path(path).suffix.lower() == ".fbx":
                from ..core import fbx_importer
                manifest = fbx_importer.import_fbx_to_project(
                    path,
                    cfg.project_path,
                    bake_vat_check=True,
                    tools_dir=cfg.tools_path,
                )
            else:
                from ..core import gltf_importer
                manifest = gltf_importer.import_glb_to_project(path, cfg.project_path)
            summary = manifest.get("summary", {})
            info = (
                f"{manifest.get('source', path)} "
                f"(网格 {summary.get('meshes', 0)}, 三角面 {summary.get('triangles', 0)}, 骨骼 {summary.get('bones', 0)})"
            )
            vat = manifest.get("vat_check")
            if isinstance(vat, dict) and vat.get("available"):
                vat_ok = bool(vat.get("parsed") and vat.get("vat_bake_ok"))
                info += f" | VAT预检={'通过' if vat_ok else '异常'}"
            self.log("OK", f"3D 模型导入完成: {info}")
            QMessageBox.information(self, "3D 模型导入完成", info)
        except Exception as exc:
            QMessageBox.critical(self, "3D 模型导入失败", str(exc))

    def run_single_test(self) -> None:
        cfg = self.get_cfg()
        if cfg.auto_open_live_console:
            self.open_live_console()
        self._run_bg("单人启动测试", lambda: runner.smart_run_map(cfg, on_log=self.log, player_count=1))

    @staticmethod
    def _detect_map_max_players(cfg: StudioConfig) -> int:
        """读取当前地图的最大人类玩家数（优先 w3i/project.toml 玩家槽位，回退 players 文本，范围 2..12）。"""
        import re as _re
        if not cfg.project_dir:
            return 12
        try:
            from ..project_meta import load_project_meta
            lni = cfg.map_lni_dir if cfg.map_name else None
            meta = load_project_meta(cfg.project_path, lni)
            user_cnt = sum(1 for ps in meta.player_slots if int(getattr(ps, "controller", 0)) == 1)
            if user_cnt >= 2:
                return min(12, user_cnt)
            nums = [int(x) for x in _re.findall(r"\d+", str(meta.players or ""))]
            if nums:
                return max(2, min(12, max(nums)))
        except Exception:
            pass
        return 12

    def run_multi_test(self) -> None:
        cfg = self.get_cfg()
        n = int(self.cmb_players.currentData() or 2)
        if cfg.auto_open_live_console:
            self.open_live_console()
        self._run_bg(f"本机 {n} 人联机测试", lambda: runner.smart_run_map(cfg, on_log=self.log, player_count=n))

    def convert_map(self, mode: str) -> None:
        cfg = self.get_cfg()
        title = "解包地图 (JSON)" if mode == "lni" else "增量打包 (.w3x)"

        def _task() -> None:
            rc = runner.convert_map(cfg, mode, on_log=self.log)
            if rc == 0:
                self.log("OK", f"{title} 完成！")
                self._project_changed_sig.emit()

        self._run_bg(title, _task)

    def _on_release(self) -> None:
        cfg = self.get_cfg()
        options = {}
        if self.bc_replace.isChecked():
            from inspect import signature
            if "bc_replace_source" not in signature(runner.build_release).parameters:
                QMessageBox.warning(self, "发布", "当前 runner 尚不支持 --bc-replace-source，已取消发布。")
                return
            options["bc_replace_source"] = True

        def _work() -> None:
            holder: List[Path] = []
            ok = runner.build_release(cfg, on_log=self.log, out_w3x_holder=holder, **options)
            if ok and holder and holder[0].is_file():
                runner.launch_w3x_with_kkwe(holder[0], cfg, on_log=self.log)

        self._run_bg("打包发布地图并验货", _work)

    def _on_kill_war3(self) -> None:
        runner.kill_war3(on_log=self.log)

    def _on_open_map_properties(self) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir:
            QMessageBox.information(self, "提示", "请先选择一个地图项目目录。")
            return
        from .map_properties_dialog import MapPropertiesDialog

        dlg = MapPropertiesDialog(cfg, on_log=self.log, parent=self)
        if dlg.exec():
            self.refresh_from_cfg()
            if getattr(dlg, "map_resized", False):
                self._project_changed_sig.emit()

    def _on_parse_tables(self) -> None:
        cfg = self.get_cfg()
        self._run_bg("解析物编表", lambda: runner.run_parse_tables(cfg, on_log=self.log))

    def _on_sync_assets(self) -> None:
        cfg = self.get_cfg()
        self._run_bg("同步地图资源", lambda: runner.run_sync_assets(cfg, on_log=self.log))

    def _on_sync_paths(self) -> None:
        cfg = self.get_cfg()

        def _task() -> None:
            logs = sync_all_paths(cfg)
            for line in logs:
                self.log("INFO", line)
            self.log("OK", f"项目路径同步完成（共 {len(logs)} 项）。")

        self._run_bg("同步项目路径配置", _task)

    def _on_env_check(self) -> None:
        cfg = self.get_cfg()

        def _task() -> None:
            items = checker.run_env_check(cfg)
            for it in items:
                msg = f"[{it.category}] {it.title} — {it.detail}"
                if it.hint:
                    msg += f"（建议: {it.hint}）"
                self.log(it.level, msg)

        self._run_bg("环境体检", _task)

    def _on_open_vscode(self) -> None:
        runner.open_in_vscode(self.get_cfg().project_path, on_log=self.log)

    def _on_sync_project_sdk(self) -> None:
        cfg = self.get_cfg()
        if not cfg.project_dir:
            self.log("WARN", "请先选择项目。")
            return
        sync = getattr(runner, "sync_project_engine_sdk", None)
        if not callable(sync):
            self.log("WARN", "当前版本尚未提供引擎库同步接口。")
            return

        def _task() -> None:
            if sync(cfg, on_log=self.log) is False:
                self.log("ERROR", "引擎库同步失败，请检查上方日志。")

        self._run_bg("同步引擎库到当前项目", _task)

    def _on_open_project_dir(self) -> None:
        runner.open_folder(self.get_cfg().project_path, create_if_missing=False, on_log=self.log)

    def _on_open_release_dir(self) -> None:
        runner.open_folder(self.get_cfg().project_path / "dist", create_if_missing=True, on_log=self.log)

    def _on_init_project(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择新建项目存放目录")
        if not d:
            return
        name, ok = QInputDialog.getText(self, "新建 War3Py 地图项目", "请输入地图/项目名称:", text="MyWar3Map")
        if not ok or not name.strip():
            return
        mname = name.strip()
        presets = [
            ("暗黑圣域防线完整模板 (纯ImGui·DX9/OpenGL2·15英雄·纯Python建造·健康体检)", "defense_rpg"),
            ("空白 6 层纯 Python 引擎模板 (仅底层框架 + 空白图)", "blank"),
        ]
        choice, ok_tpl = QInputDialog.getItem(
            self,
            "选择项目模板",
            "请选择要创建的地图模板:",
            [p[0] for p in presets],
            0,
            False,
        )
        if not ok_tpl:
            return
        preset_key = dict(presets).get(choice, "defense_rpg")
        target = Path(d) / mname
        cfg = self.get_cfg()

        def _task() -> None:
            ok_init = runner.init_new_project(target, mname, cfg=cfg, template_preset=preset_key, on_log=self.log)
            if ok_init:
                cfg.project_dir = str(target)
                cfg.map_name = mname
                cfg.record_recent_project(str(target), mname)
                save_config(cfg)
                self.sig_refresh_needed.emit()
                self._project_changed_sig.emit()

        self._run_bg(f"初始化项目 {mname}", _task)

    # ── 日志展示 ─────────────────────────────────────────────────────────────
    def _append_log_ui(self, level: str, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        lv = (level or "INFO").upper()
        self._log_buffer.append((ts, lv, msg))
        if len(self._log_buffer) > 4000:
            self._log_buffer = self._log_buffer[-3000:]
        if self._matches_filter(lv, msg):
            self._insert_colored_line(ts, lv, msg)

    def _matches_filter(self, lv: str, msg: str) -> bool:
        sel = self.cmb_log_level.currentText()
        if sel != "全部" and lv != sel:
            return False
        q = self.ed_log_filter.text().strip().lower()
        if q and q not in msg.lower() and q not in lv.lower():
            return False
        return True

    def _insert_colored_line(self, ts: str, lv: str, msg: str) -> None:
        from .theme import get_log_colors

        cfg = self.get_cfg()
        col_map = get_log_colors(cfg.theme_palette or "dark")
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(col_map.get(lv, col_map["default"])))
        cur = self.txt_log.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        cur.insertText(f"[{ts}] [{lv:5s}] {msg}\n", fmt)
        self.txt_log.setTextCursor(cur)
        self.txt_log.ensureCursorVisible()

    def _rerender_log(self) -> None:
        self.txt_log.clear()
        for ts, lv, msg in self._log_buffer:
            if self._matches_filter(lv, msg):
                self._insert_colored_line(ts, lv, msg)

    def clear_log(self) -> None:
        self._log_buffer.clear()
        self.txt_log.clear()

    def _copy_log(self) -> None:
        QApplication.clipboard().setText(self.txt_log.toPlainText())
        self.log("INFO", "已复制当前日志到剪贴板。")
