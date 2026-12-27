"""Qt6 原生系统设置中心（外观与分界面壁纸、快捷键录制器、环境路径、可扩展设置）。"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..config import DEFAULT_SHORTCUTS, SHORTCUT_DEFS, StudioConfig, save_config
from ..core import render_preset_library
from .theme import QT_THEMES, get_app_qicon


_RENDER_PRESET_KEY = "render_preset_default"
_VISUAL_QA_CAPTURE_KEY = "visual_qa_auto_capture"
_VISUAL_QA_RESOLUTION_KEY = "visual_qa_resolution"
_VISUAL_QA_RESOLUTIONS = ("1600x900", "1920x1080")
_X64_RENDERER_ENABLED_KEY = "renderer_x64_enabled"
_X64_RENDERER_MODE_KEY = "renderer_x64_mode"
_X64_RENDERER_TIER_KEY = "renderer_x64_default_tier"
_X64_RENDERER_PATH_KEY = "renderer_x64_path"
_X64_RENDERER_MODE = "FULL_WORLD_BYPASS"
_X64_RENDERER_DEFAULT_TIER = 4
_V060_PRESET_LABELS = {
    "v060_dark_sanctuary_nextgen": "暗黑圣域（DarkSanctuary）",
    "v060_golden_hour_nextgen": "黄金时刻（GoldenHour）",
    "v060_frost_citadel_nextgen": "冰霜城塞（FrostCitadel）",
}


def _render_preset_entries() -> List[Tuple[str, str]]:
    """从内置目录同步 v0.6.0 预设，目录变化时 UI 自动跟随。"""
    entries: List[Tuple[str, str]] = [("Neutral", "中性（Neutral）")]
    available = list(dict.fromkeys(render_preset_library.list_all_presets()))
    preferred = (
        "v060_dark_sanctuary_nextgen",
        "v060_golden_hour_nextgen",
        "v060_frost_citadel_nextgen",
    )
    names = [name for name in preferred if name in available]
    names.extend(name for name in available if name.startswith("v060_") and name not in names)
    for name in names:
        suffix = name.removeprefix("v060_").removesuffix("_nextgen")
        label = _V060_PRESET_LABELS.get(name, f"{suffix.replace('_', ' ').title()}（{suffix.replace('_', '')}）")
        entries.append((name, label))
    return entries


def _extra_value(extra: dict[str, Any], key: str, *aliases: str) -> Any:
    for candidate in (key, *aliases):
        if candidate in extra:
            return extra[candidate]
    return None


def _store_extra_value(extra: dict[str, Any], key: str, value: Any, *aliases: str) -> None:
    extra[key] = value
    for alias in aliases:
        if alias in extra:
            extra[alias] = value


def _normalise_render_settings(extra: dict[str, Any]) -> Tuple[str, bool, str]:
    available = {key for key, _label in _render_preset_entries()}
    preset = str(_extra_value(extra, _RENDER_PRESET_KEY, "default_render_preset", "render_preset") or "Neutral")
    if preset not in available:
        preset = "Neutral"
    raw_capture = _extra_value(extra, _VISUAL_QA_CAPTURE_KEY, "live_visual_qa_auto_capture", "visual_qa_enabled")
    if isinstance(raw_capture, str):
        capture = raw_capture.strip().lower() in {"1", "true", "yes", "on"}
    else:
        capture = bool(raw_capture) if raw_capture is not None else False
    resolution = str(_extra_value(extra, _VISUAL_QA_RESOLUTION_KEY, "live_visual_qa_resolution") or "1600x900")
    if resolution not in _VISUAL_QA_RESOLUTIONS:
        resolution = "1600x900"
    return preset, capture, resolution


def _normalise_x64_renderer_settings(extra: dict[str, Any]) -> Tuple[bool, int, str]:
    """Read optional v2.0 renderer settings with bounded fallbacks."""

    raw_enabled = _extra_value(
        extra,
        _X64_RENDERER_ENABLED_KEY,
        "mmr_renderer_64_enabled",
        "x64_renderer_enabled",
    )
    if isinstance(raw_enabled, str):
        enabled = raw_enabled.strip().lower() in {"1", "true", "yes", "on"}
    else:
        enabled = bool(raw_enabled) if raw_enabled is not None else False

    raw_tier = _extra_value(
        extra,
        _X64_RENDERER_TIER_KEY,
        "renderer_x64_quality_tier",
        "mmr_renderer_64_tier",
    )
    try:
        tier = int(raw_tier)
    except (TypeError, ValueError):
        tier = _X64_RENDERER_DEFAULT_TIER
    tier = max(0, min(4, tier))

    renderer_path = str(
        _extra_value(
            extra,
            _X64_RENDERER_PATH_KEY,
            "mmr_renderer_64_path",
            "renderer_64_path",
        )
        or ""
    ).strip()
    return enabled, tier, renderer_path


class QtSettingsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget,
        cfg: StudioConfig,
        on_applied: Callable[[], None],
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_applied = on_applied

        self.setWindowTitle("系统设置中心 — PY作图小助手")
        self.setWindowIcon(get_app_qicon())
        self.resize(760, 620)
        self.setModal(True)

        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(14, 14, 14, 14)
        root_lay.setSpacing(10)

        self.tabs = QTabWidget()
        root_lay.addWidget(self.tabs, 1)

        self._build_appearance_tab()
        self._build_render_qa_tab()
        self._build_shortcuts_tab()
        self._build_paths_tab()

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_apply = QPushButton("应用")
        btn_apply.clicked.connect(lambda: self._save(close_after=False))
        btn_ok = QPushButton("保存并关闭")
        btn_ok.setProperty("accent", "primary")
        btn_ok.clicked.connect(lambda: self._save(close_after=True))
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_apply)
        btn_row.addWidget(btn_ok)
        root_lay.addLayout(btn_row)

    # ── 1. 外观与背景 ────────────────────────────────────────────────────────
    def _build_appearance_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self.cmb_theme = QComboBox()
        self._theme_keys = list(QT_THEMES.keys())
        for k in self._theme_keys:
            self.cmb_theme.addItem(QT_THEMES[k]["name"], k)
        cur_idx = self._theme_keys.index(self.cfg.theme_palette) if self.cfg.theme_palette in self._theme_keys else 0
        self.cmb_theme.setCurrentIndex(cur_idx)
        form.addRow("主题配色:", self.cmb_theme)

        self.chk_bg = QCheckBox("启用动漫二次元壁纸背景（GPU 单窗合成，零卡顿）")
        self.chk_bg.setChecked(bool(self.cfg.show_catgirl_bg))
        form.addRow("背景开关:", self.chk_bg)

        op_row = QHBoxLayout()
        self.sld_opacity = QSlider(Qt.Orientation.Horizontal)
        self.sld_opacity.setRange(10, 75)
        self.sld_opacity.setValue(int(round(float(self.cfg.catgirl_opacity) * 100)))
        self.lbl_opacity = QLabel(f"{self.sld_opacity.value()}%")
        self.lbl_opacity.setMinimumWidth(42)
        self.sld_opacity.valueChanged.connect(lambda v: self.lbl_opacity.setText(f"{v}%"))
        op_row.addWidget(self.sld_opacity, 1)
        op_row.addWidget(self.lbl_opacity)
        form.addRow("壁纸可见度:", op_row)

        self.ed_bg_wb = self._make_bg_picker(form, "工作台自定义壁纸:", self.cfg.custom_bg_workbench)
        self.ed_bg_obj = self._make_bg_picker(form, "物编页自定义壁纸:", self.cfg.custom_bg_objects)
        self.ed_bg_ter = self._make_bg_picker(form, "地形页自定义壁纸:", self.cfg.custom_bg_terrain)

        lay.addLayout(form)
        lay.addStretch(1)
        self.tabs.addTab(tab, "🎨 外观与壁纸")

    def _build_render_qa_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        group = QGroupBox("v0.6.0 次世代渲染与实时视觉质检")
        form = QFormLayout(group)
        form.setSpacing(10)
        extra = dict(self.cfg.extra_settings or {})
        preset, capture, resolution = _normalise_render_settings(extra)
        renderer_enabled, renderer_tier, renderer_path = _normalise_x64_renderer_settings(extra)

        self.cmb_render_preset = QComboBox()
        for key, label in _render_preset_entries():
            self.cmb_render_preset.addItem(label, key)
        preset_idx = self.cmb_render_preset.findData(preset)
        self.cmb_render_preset.setCurrentIndex(max(0, preset_idx))

        self.chk_visual_qa_capture = QCheckBox("启用实时视觉质检自动截图")
        self.chk_visual_qa_capture.setChecked(capture)
        self.cmb_visual_qa_resolution = QComboBox()
        self.cmb_visual_qa_resolution.addItem("1600 × 900", "1600x900")
        self.cmb_visual_qa_resolution.addItem("1920 × 1080", "1920x1080")
        resolution_idx = self.cmb_visual_qa_resolution.findData(resolution)
        self.cmb_visual_qa_resolution.setCurrentIndex(max(0, resolution_idx))

        form.addRow("默认渲染预设:", self.cmb_render_preset)
        form.addRow("自动截图:", self.chk_visual_qa_capture)
        form.addRow("质检分辨率:", self.cmb_visual_qa_resolution)
        lay.addWidget(group)

        renderer_group = QGroupBox("v2.0 64-bit standalone renderer")
        renderer_form = QFormLayout(renderer_group)
        renderer_form.setSpacing(10)

        self.chk_renderer_x64 = QCheckBox("Enable Mode 3 (FULL_WORLD_BYPASS)")
        self.chk_renderer_x64.setObjectName("rendererX64Enabled")
        self.chk_renderer_x64.setChecked(renderer_enabled)
        self.chk_renderer_x64_enabled = self.chk_renderer_x64
        self.chk_full_world_bypass = self.chk_renderer_x64

        self.lbl_renderer_x64_mode = QLabel("Mode 3 · FULL_WORLD_BYPASS")
        self.lbl_renderer_x64_mode.setObjectName("rendererX64Mode")
        renderer_form.addRow("Takeover mode", self.lbl_renderer_x64_mode)
        renderer_form.addRow("Renderer switch", self.chk_renderer_x64)

        self.cmb_renderer_x64_tier = QComboBox()
        self.cmb_renderer_x64_tier.setObjectName("rendererX64Tier")
        for tier in range(5):
            self.cmb_renderer_x64_tier.addItem(f"Tier {tier}", tier)
        self.cmb_renderer_x64_tier.setCurrentIndex(renderer_tier)
        self.cmb_renderer_x64_quality_tier = self.cmb_renderer_x64_tier
        renderer_form.addRow("Default quality", self.cmb_renderer_x64_tier)

        renderer_path_row = QHBoxLayout()
        self.ed_renderer_x64_path = QLineEdit(renderer_path)
        self.ed_renderer_x64_path.setObjectName("rendererX64Path")
        self.ed_renderer_x64_path.setPlaceholderText("mmr_renderer_64.exe (leave blank for auto-discovery)")
        self.ed_mmr_renderer_64 = self.ed_renderer_x64_path
        btn_renderer_path = QPushButton("Browse...")
        btn_renderer_path.clicked.connect(lambda: self._pick_renderer(self.ed_renderer_x64_path))
        renderer_path_row.addWidget(self.ed_renderer_x64_path, 1)
        renderer_path_row.addWidget(btn_renderer_path)
        renderer_form.addRow("Renderer executable", renderer_path_row)
        lay.addWidget(renderer_group)

        note = QLabel("预设列表会自动同步内置预设库。启用自动截图后，实时视觉质检使用这里保存的分辨率。")
        note.setWordWrap(True)
        note.setProperty("role", "muted")
        lay.addWidget(note)
        lay.addStretch(1)
        self.tabs.addTab(tab, "🖼 渲染与视觉质检")

    def _make_bg_picker(self, form: QFormLayout, label: str, init_val: str) -> QLineEdit:
        row = QHBoxLayout()
        ed = QLineEdit(init_val or "")
        ed.setPlaceholderText("留空则使用内置专属插画")
        btn_pick = QPushButton("选择图片")
        btn_pick.clicked.connect(lambda: self._pick_image(ed))
        btn_clr = QPushButton("恢复默认")
        btn_clr.clicked.connect(lambda: ed.setText(""))
        row.addWidget(ed, 1)
        row.addWidget(btn_pick)
        row.addWidget(btn_clr)
        form.addRow(label, row)
        return ed

    def _pick_image(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "选择壁纸图片", "", "图片文件 (*.png *.jpg *.jpeg *.webp *.bmp)"
        )
        if path:
            target.setText(path)

    # ── 2. 快捷键设置 ────────────────────────────────────────────────────────
    def _build_shortcuts_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)

        head = QHBoxLayout()
        tip = QLabel("点击输入框直接按下目标组合键即可录制，自动检测按键冲突。")
        tip.setObjectName("Muted")
        btn_reset = QPushButton("恢复全部默认快捷键")
        btn_reset.clicked.connect(self._reset_shortcuts)
        head.addWidget(tip, 1)
        head.addWidget(btn_reset)
        lay.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)
        form.setSpacing(8)

        self._shortcut_edits: Dict[str, QKeySequenceEdit] = {}
        for key, label, default_val, desc in SHORTCUT_DEFS:
            cur = (self.cfg.shortcuts or {}).get(key, default_val)
            row = QHBoxLayout()
            kse = QKeySequenceEdit(QKeySequence(cur))
            kse.setMaximumSequenceLength(1)
            kse.setToolTip(desc)
            btn_clr = QPushButton("清除")
            btn_clr.setFixedWidth(56)
            btn_clr.clicked.connect(lambda _=False, w=kse: w.clear())
            lbl_desc = QLabel(desc)
            lbl_desc.setObjectName("Muted")
            row.addWidget(kse, 0)
            row.addWidget(btn_clr, 0)
            row.addWidget(lbl_desc, 1)
            form.addRow(f"{label}:", row)
            self._shortcut_edits[key] = kse

        scroll.setWidget(inner)
        lay.addWidget(scroll, 1)
        self.tabs.addTab(tab, "⌨ 快捷键")

    def _reset_shortcuts(self) -> None:
        for key, kse in self._shortcut_edits.items():
            kse.setKeySequence(QKeySequence(DEFAULT_SHORTCUTS.get(key, "")))

    # ── 3. 环境与路径 ────────────────────────────────────────────────────────
    def _build_paths_tab(self) -> None:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)

        self.ed_war3 = self._make_dir_picker(form, "魔兽3 客户端目录:", self.cfg.war3_dir)
        self.ed_kkwe = self._make_dir_picker(form, "KKWE 目录:", self.cfg.kkwe_dir)
        self.ed_py32 = self._make_dir_picker(form, "32位 Python 目录:", self.cfg.python32_dir)

        self.spn_port = QSpinBox()
        self.spn_port.setRange(1024, 65535)
        self.spn_port.setValue(int(self.cfg.debug_bridge_port or 15679))
        form.addRow("实时调试桥端口:", self.spn_port)

        self.ed_repo = QLineEdit(self.cfg.update_repo_url or "")
        form.addRow("更新仓库地址:", self.ed_repo)

        lay.addLayout(form)
        lay.addStretch(1)
        self.tabs.addTab(tab, "⚙ 环境与路径")

    def _make_dir_picker(self, form: QFormLayout, label: str, init_val: str) -> QLineEdit:
        row = QHBoxLayout()
        ed = QLineEdit(init_val or "")
        btn = QPushButton("浏览...")
        btn.clicked.connect(lambda: self._pick_dir(ed))
        row.addWidget(ed, 1)
        row.addWidget(btn)
        form.addRow(label, row)
        return ed

    def _pick_dir(self, target: QLineEdit) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择目录", target.text().strip())
        if d:
            target.setText(d)

    # ── 保存与应用 ───────────────────────────────────────────────────────────
    def _pick_renderer(self, target: QLineEdit) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select mmr_renderer_64.exe",
            target.text().strip(),
            "mmr_renderer_64.exe (mmr_renderer_64.exe);;Executable files (*.exe);;All files (*)",
        )
        if path:
            target.setText(path)

    def _save(self, close_after: bool) -> None:
        # 校验快捷键冲突
        seen: Dict[str, str] = {}
        new_shortcuts: Dict[str, str] = {}
        label_map = {k: lbl for k, lbl, _d, _desc in SHORTCUT_DEFS}
        for key, kse in self._shortcut_edits.items():
            seq_str = kse.keySequence().toString(QKeySequence.SequenceFormat.PortableText).strip()
            if seq_str:
                low = seq_str.lower()
                if low in seen:
                    QMessageBox.warning(
                        self,
                        "快捷键冲突",
                        f"快捷键 [{seq_str}] 同时分配给了「{seen[low]}」与「{label_map[key]}」，请修改后再保存。",
                    )
                    return
                seen[low] = label_map[key]
            new_shortcuts[key] = seq_str

        self.cfg.theme_palette = str(self.cmb_theme.currentData() or "dark")
        self.cfg.show_catgirl_bg = self.chk_bg.isChecked()
        self.cfg.catgirl_opacity = round(self.sld_opacity.value() / 100.0, 2)
        self.cfg.custom_bg_workbench = self.ed_bg_wb.text().strip()
        self.cfg.custom_bg_objects = self.ed_bg_obj.text().strip()
        self.cfg.custom_bg_terrain = self.ed_bg_ter.text().strip()
        self.cfg.shortcuts = new_shortcuts
        self.cfg.war3_dir = self.ed_war3.text().strip()
        self.cfg.kkwe_dir = self.ed_kkwe.text().strip()
        self.cfg.python32_dir = self.ed_py32.text().strip()
        self.cfg.debug_bridge_port = int(self.spn_port.value())
        self.cfg.update_repo_url = self.ed_repo.text().strip()
        extra = dict(self.cfg.extra_settings or {})
        _store_extra_value(
            extra,
            _RENDER_PRESET_KEY,
            str(self.cmb_render_preset.currentData() or "Neutral"),
            "default_render_preset",
            "render_preset",
        )
        _store_extra_value(
            extra,
            _VISUAL_QA_CAPTURE_KEY,
            bool(self.chk_visual_qa_capture.isChecked()),
            "live_visual_qa_auto_capture",
            "visual_qa_enabled",
        )
        _store_extra_value(
            extra,
            _VISUAL_QA_RESOLUTION_KEY,
            str(self.cmb_visual_qa_resolution.currentData() or "1600x900"),
            "live_visual_qa_resolution",
        )
        x64_enabled = bool(self.chk_renderer_x64.isChecked())
        x64_tier = max(0, min(4, int(self.cmb_renderer_x64_tier.currentData() or 0)))
        x64_path = self.ed_renderer_x64_path.text().strip()
        _store_extra_value(extra, _X64_RENDERER_ENABLED_KEY, x64_enabled, "mmr_renderer_64_enabled", "x64_renderer_enabled")
        _store_extra_value(extra, _X64_RENDERER_MODE_KEY, _X64_RENDERER_MODE, "renderer_x64_takeover_mode")
        _store_extra_value(extra, _X64_RENDERER_TIER_KEY, x64_tier, "renderer_x64_quality_tier", "mmr_renderer_64_tier")
        _store_extra_value(extra, _X64_RENDERER_PATH_KEY, x64_path, "mmr_renderer_64_path", "renderer_64_path")
        self.cfg.extra_settings = extra

        save_config(self.cfg)
        self.on_applied()
        if close_after:
            self.accept()
