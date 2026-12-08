"""Qt6 地图属性设置弹窗（基本信息/版本号、载入画面、选项与迷雾环境、12 玩家与队伍配置）。"""

from __future__ import annotations

from typing import Callable, List, Tuple

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..config import StudioConfig
from ..project_meta import (
    CAMPAIGN_LOADING_SCREENS,
    CONTROLLER_LABELS,
    FOG_STYLE_LABELS,
    GAME_DATA_SET_LABELS,
    LIGHTING_PRESETS,
    PlayerSlot,
    ProjectMeta,
    RACE_LABELS,
    SOUND_ENV_PRESETS,
    TeamSlot,
    WAR3_PLAYER_COLORS,
    WEATHER_PRESETS,
    apply_meta_to_lni,
    load_project_meta,
    save_project_meta,
)


def _rgba_spin_row(rgba: Tuple[int, int, int, int]) -> Tuple[QWidget, Tuple[QSpinBox, QSpinBox, QSpinBox, QSpinBox]]:
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    spins: List[QSpinBox] = []
    for label, val in zip(("R", "G", "B", "A"), rgba):
        lay.addWidget(QLabel(label))
        sp = QSpinBox()
        sp.setRange(0, 255)
        sp.setValue(int(val))
        sp.setMaximumWidth(64)
        lay.addWidget(sp)
        spins.append(sp)
    lay.addStretch(1)
    return w, (spins[0], spins[1], spins[2], spins[3])


class MapPropertiesDialog(QDialog):
    """完整地图属性弹窗：保存时同步写入 project.toml、二进制 map/war3map.w3i 与 map/war3map.j。"""

    def __init__(
        self,
        cfg: StudioConfig,
        on_log: Callable[[str, str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_log = on_log
        self.setWindowTitle(f"🗺 地图属性设置 — {cfg.map_name or '未选择地图'}")
        self.resize(860, 640)

        self._meta = load_project_meta(cfg.project_path, cfg.map_lni_dir, default_name=cfg.map_name or "War3Py Map")

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_basic_tab(), "📝 基本信息与版本")
        self.tabs.addTab(self._build_loading_tab(), "🖼 载入画面")
        self.tabs.addTab(self._build_env_tab(), "🌦 选项与迷雾环境")
        self.tabs.addTab(self._build_players_teams_tab(), "🚩 玩家与队伍")
        root.addWidget(self.tabs, 1)

        btn_row = QHBoxLayout()
        tip = QLabel("保存后自动写入 project.toml、二进制 map/war3map.w3i 与 map/war3map.j")
        tip.setProperty("role", "muted")
        btn_row.addWidget(tip, 1)
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("💾 保存并同步到地图")
        btn_save.setProperty("accent", "primary")
        btn_save.setMinimumHeight(34)
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

    # ── Tab 1: 基本信息与版本 ────────────────────────────────────────────────
    def _build_basic_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.ed_real_name = QLineEdit(self._meta.real_name)
        self.ed_version = QLineEdit(self._meta.version)
        self.chk_auto_bump = QCheckBox("每次「打包发布地图」成功后自动递增小版本号")
        self.chk_auto_bump.setChecked(self._meta.auto_bump_version)
        self.ed_author = QLineEdit(self._meta.author)
        self.ed_players = QLineEdit(self._meta.players)
        self.ed_desc = QTextEdit()
        self.ed_desc.setPlainText(self._meta.description)
        self.ed_desc.setMinimumHeight(140)

        form.addRow("地图名称:", self.ed_real_name)
        form.addRow("当前版本号:", self.ed_version)
        form.addRow("", self.chk_auto_bump)
        form.addRow("作者:", self.ed_author)
        form.addRow("推荐玩家:", self.ed_players)
        form.addRow("地图简介:", self.ed_desc)
        return tab

    # ── Tab 2: 载入画面 ─────────────────────────────────────────────────────
    def _build_loading_tab(self) -> QWidget:
        tab = QWidget()
        form = QFormLayout(tab)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(10)

        self.cmb_load_mode = QComboBox()
        self.cmb_load_mode.addItem("默认载入图", "default")
        self.cmb_load_mode.addItem("战役内置载入图", "campaign")
        self.cmb_load_mode.addItem("自定义导入载入图 (.mdx)", "custom")
        idx = self.cmb_load_mode.findData(self._meta.loading_mode)
        self.cmb_load_mode.setCurrentIndex(max(0, idx))

        self.cmb_campaign_ls = QComboBox()
        for cid, clbl in CAMPAIGN_LOADING_SCREENS:
            self.cmb_campaign_ls.addItem(f"{cid}: {clbl}", cid)
        cidx = self.cmb_campaign_ls.findData(self._meta.loading_index)
        if cidx >= 0:
            self.cmb_campaign_ls.setCurrentIndex(cidx)

        self.ed_load_path = QLineEdit(self._meta.loading_path)
        self.ed_load_path.setPlaceholderText(r"例如：LoadingScreen.mdx")
        self.ed_load_title = QLineEdit(self._meta.loading_title)
        self.ed_load_subtitle = QLineEdit(self._meta.loading_subtitle)
        self.ed_load_text = QTextEdit()
        self.ed_load_text.setPlainText(self._meta.loading_text)
        self.ed_load_text.setMinimumHeight(120)

        form.addRow("载入画面模式:", self.cmb_load_mode)
        form.addRow("战役预设序号:", self.cmb_campaign_ls)
        form.addRow("自定义模型路径:", self.ed_load_path)
        form.addRow("载入标题:", self.ed_load_title)
        form.addRow("载入子标题:", self.ed_load_subtitle)
        form.addRow("载入说明文本:", self.ed_load_text)
        return tab

    # ── Tab 3: 选项与迷雾环境 ───────────────────────────────────────────────
    def _build_env_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        # 选项组
        gb_opt = QGroupBox("地图常用选项")
        og = QGridLayout(gb_opt)
        self.cmb_game_data = QComboBox()
        for k, v in GAME_DATA_SET_LABELS.items():
            self.cmb_game_data.addItem(v, k)
        gidx = self.cmb_game_data.findData(self._meta.game_data_set)
        if gidx >= 0:
            self.cmb_game_data.setCurrentIndex(gidx)
        og.addWidget(QLabel("游戏数据设置:"), 0, 0)
        og.addWidget(self.cmb_game_data, 0, 1)

        self.chk_custom_forces = QCheckBox("使用自定义势力 (队伍)")
        self.chk_custom_forces.setChecked(self._meta.custom_forces)
        self.chk_fixed_players = QCheckBox("固定玩家设置")
        self.chk_fixed_players.setChecked(self._meta.fixed_player_settings)
        self.chk_hide_minimap = QCheckBox("预览画面隐藏小地图")
        self.chk_hide_minimap.setChecked(self._meta.hide_minimap)
        self.chk_masked_vis = QCheckBox("迷雾区域部分可见")
        self.chk_masked_vis.setChecked(self._meta.masked_areas_partially_visible)
        self.chk_wave_cliff = QCheckBox("悬崖岸边显示水波")
        self.chk_wave_cliff.setChecked(self._meta.show_water_waves_cliff)
        self.chk_wave_roll = QCheckBox("起伏岸边显示水波")
        self.chk_wave_roll.setChecked(self._meta.show_water_waves_rolling)
        self.chk_item_cls = QCheckBox("使用物品分类系统")
        self.chk_item_cls.setChecked(self._meta.use_item_classification)

        og.addWidget(self.chk_custom_forces, 1, 0)
        og.addWidget(self.chk_fixed_players, 1, 1)
        og.addWidget(self.chk_hide_minimap, 2, 0)
        og.addWidget(self.chk_masked_vis, 2, 1)
        og.addWidget(self.chk_wave_cliff, 3, 0)
        og.addWidget(self.chk_wave_roll, 3, 1)
        og.addWidget(self.chk_item_cls, 4, 0)
        lay.addWidget(gb_opt)

        # 迷雾组
        gb_fog = QGroupBox("地形迷雾")
        ff = QFormLayout(gb_fog)
        self.chk_use_fog = QCheckBox("启用地形迷雾")
        self.chk_use_fog.setChecked(self._meta.use_terrain_fog)
        self.cmb_fog_style = QComboBox()
        for k, v in FOG_STYLE_LABELS.items():
            self.cmb_fog_style.addItem(v, k)
        fidx = self.cmb_fog_style.findData(self._meta.fog_style)
        if fidx >= 0:
            self.cmb_fog_style.setCurrentIndex(fidx)
        self.sp_fog_start = QDoubleSpinBox()
        self.sp_fog_start.setRange(0.0, 50000.0)
        self.sp_fog_start.setValue(self._meta.fog_z_start)
        self.sp_fog_end = QDoubleSpinBox()
        self.sp_fog_end.setRange(0.0, 50000.0)
        self.sp_fog_end.setValue(self._meta.fog_z_end)
        self.sp_fog_density = QDoubleSpinBox()
        self.sp_fog_density.setRange(0.0, 10.0)
        self.sp_fog_density.setSingleStep(0.05)
        self.sp_fog_density.setValue(self._meta.fog_density)
        fog_color_w, self.sp_fog_rgba = _rgba_spin_row(self._meta.fog_color)

        ff.addRow("", self.chk_use_fog)
        ff.addRow("迷雾曲线:", self.cmb_fog_style)
        ff.addRow("Z 轴起点:", self.sp_fog_start)
        ff.addRow("Z 轴终点:", self.sp_fog_end)
        ff.addRow("密度:", self.sp_fog_density)
        ff.addRow("迷雾颜色:", fog_color_w)
        lay.addWidget(gb_fog)

        # 环境组
        gb_env = QGroupBox("气候、光照与水色")
        ef = QFormLayout(gb_env)
        self.chk_weather = QCheckBox("启用全局天气")
        self.chk_weather.setChecked(self._meta.use_global_weather)
        self.cmb_weather = QComboBox()
        for code, lbl in WEATHER_PRESETS:
            self.cmb_weather.addItem(f"{lbl} ({code})", code)
        widx = self.cmb_weather.findData(self._meta.global_weather)
        if widx >= 0:
            self.cmb_weather.setCurrentIndex(widx)

        self.chk_sound = QCheckBox("自定义音效环境")
        self.chk_sound.setChecked(self._meta.use_custom_sound_env)
        self.cmb_sound = QComboBox()
        self.cmb_sound.setEditable(True)
        for s in SOUND_ENV_PRESETS:
            self.cmb_sound.addItem(s)
        if self._meta.sound_env:
            self.cmb_sound.setCurrentText(self._meta.sound_env)

        self.chk_light = QCheckBox("自定义光照环境")
        self.chk_light.setChecked(self._meta.use_custom_light_env)
        self.cmb_light = QComboBox()
        for code, lbl in LIGHTING_PRESETS:
            self.cmb_light.addItem(f"{lbl} ({code})", code)
        lidx = self.cmb_light.findData(self._meta.light_env)
        if lidx >= 0:
            self.cmb_light.setCurrentIndex(lidx)

        self.chk_water = QCheckBox("自定义水面染色")
        self.chk_water.setChecked(self._meta.use_water_color)
        water_color_w, self.sp_water_rgba = _rgba_spin_row(self._meta.water_color)

        ef.addRow(self.chk_weather, self.cmb_weather)
        ef.addRow(self.chk_sound, self.cmb_sound)
        ef.addRow(self.chk_light, self.cmb_light)
        ef.addRow(self.chk_water, water_color_w)
        lay.addWidget(gb_env)
        lay.addStretch(1)
        scroll.setWidget(inner)
        return scroll

    # ── Tab 4: 12 玩家与队伍 ────────────────────────────────────────────────
    def _build_players_teams_tab(self) -> QWidget:
        tab = QWidget()
        lay = QVBoxLayout(tab)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(10)

        lay.addWidget(QLabel("玩家槽位（玩家 1 ~ 12，控制者设为「没有」则不启用该槽位）："))
        self.tbl_players = QTableWidget(12, 5)
        self.tbl_players.setHorizontalHeaderLabels(["槽位", "玩家名称", "控制者", "种族", "固定出生点"])
        self.tbl_players.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.tbl_players.verticalHeader().setVisible(False)

        slot_map = {p.slot: p for p in self._meta.player_slots}
        self._player_widgets: List[Tuple[QLineEdit, QComboBox, QComboBox, QCheckBox]] = []
        for i in range(12):
            ps = slot_map.get(i, PlayerSlot(slot=i, controller=0))
            it_slot = QTableWidgetItem(f"玩家 {i + 1}")
            it_slot.setFlags(Qt.ItemFlag.ItemIsEnabled)
            it_slot.setForeground(QColor(WAR3_PLAYER_COLORS[i]))
            self.tbl_players.setItem(i, 0, it_slot)

            ed_nm = QLineEdit(ps.name or f"玩家 {i + 1}")
            cmb_ctrl = QComboBox()
            for k, v in CONTROLLER_LABELS.items():
                cmb_ctrl.addItem(v, k)
            ci = cmb_ctrl.findData(ps.controller)
            if ci >= 0:
                cmb_ctrl.setCurrentIndex(ci)

            cmb_race = QComboBox()
            for k, v in RACE_LABELS.items():
                cmb_race.addItem(v, k)
            ri = cmb_race.findData(ps.race)
            if ri >= 0:
                cmb_race.setCurrentIndex(ri)

            chk_fix = QCheckBox()
            chk_fix.setChecked(ps.fixed_start)
            fix_w = QWidget()
            fl = QHBoxLayout(fix_w)
            fl.setContentsMargins(0, 0, 0, 0)
            fl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            fl.addWidget(chk_fix)

            self.tbl_players.setCellWidget(i, 1, ed_nm)
            self.tbl_players.setCellWidget(i, 2, cmb_ctrl)
            self.tbl_players.setCellWidget(i, 3, cmb_race)
            self.tbl_players.setCellWidget(i, 4, fix_w)
            self._player_widgets.append((ed_nm, cmb_ctrl, cmb_race, chk_fix))
        lay.addWidget(self.tbl_players, 3)

        # 队伍表
        t_head = QHBoxLayout()
        t_head.addWidget(QLabel("队伍 / 势力设置（成员填 1~12 逗号分隔，如 1,2,3）："), 1)
        b_add_team = QPushButton("＋ 添加队伍")
        b_add_team.clicked.connect(self._add_team_row)
        b_del_team = QPushButton("🗑 删除选中队伍")
        b_del_team.clicked.connect(self._del_team_row)
        t_head.addWidget(b_add_team)
        t_head.addWidget(b_del_team)
        lay.addLayout(t_head)

        self.tbl_teams = QTableWidget(0, 7)
        self.tbl_teams.setHorizontalHeaderLabels(
            ["队伍名称", "玩家编号", "结盟", "结盟胜利", "共享视野", "共享控制", "高级控制"]
        )
        self.tbl_teams.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tbl_teams.verticalHeader().setVisible(False)
        for team in self._meta.team_slots or [TeamSlot(name="队伍 1", players=[1])]:
            self._append_team_row(team)
        lay.addWidget(self.tbl_teams, 2)
        return tab

    def _append_team_row(self, team: TeamSlot) -> None:
        r = self.tbl_teams.rowCount()
        self.tbl_teams.insertRow(r)
        self.tbl_teams.setItem(r, 0, QTableWidgetItem(team.name or f"队伍 {r + 1}"))
        self.tbl_teams.setItem(r, 1, QTableWidgetItem(",".join(str(p) for p in team.players)))
        for col, flag_val in enumerate(
            (team.allied, team.allied_victory, team.share_vision, team.share_unit_control, team.share_adv_control),
            start=2,
        ):
            chk = QCheckBox()
            chk.setChecked(bool(flag_val))
            cw = QWidget()
            cl = QHBoxLayout(cw)
            cl.setContentsMargins(0, 0, 0, 0)
            cl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cl.addWidget(chk)
            self.tbl_teams.setCellWidget(r, col, cw)

    def _add_team_row(self) -> None:
        self._append_team_row(TeamSlot(name=f"队伍 {self.tbl_teams.rowCount() + 1}", players=[]))

    def _del_team_row(self) -> None:
        r = self.tbl_teams.currentRow()
        if r >= 0 and self.tbl_teams.rowCount() > 1:
            self.tbl_teams.removeRow(r)

    # ── 保存逻辑 ─────────────────────────────────────────────────────────────
    def _collect_meta(self) -> ProjectMeta:
        slot_old = {p.slot: p for p in self._meta.player_slots}
        players: List[PlayerSlot] = []
        for i, (ed_nm, cmb_ctrl, cmb_race, chk_fix) in enumerate(self._player_widgets):
            old = slot_old.get(i)
            players.append(
                PlayerSlot(
                    slot=i,
                    name=ed_nm.text().strip() or f"玩家 {i + 1}",
                    controller=int(cmb_ctrl.currentData() or 0),
                    race=int(cmb_race.currentData() or 0),
                    fixed_start=chk_fix.isChecked(),
                    start_x=old.start_x if old else 0.0,
                    start_y=old.start_y if old else 0.0,
                )
            )

        teams: List[TeamSlot] = []
        for r in range(self.tbl_teams.rowCount()):
            nm = (self.tbl_teams.item(r, 0).text() if self.tbl_teams.item(r, 0) else f"队伍 {r + 1}").strip()
            raw_p = (self.tbl_teams.item(r, 1).text() if self.tbl_teams.item(r, 1) else "").strip()
            plist: List[int] = []
            for tok in raw_p.replace("，", ",").split(","):
                tok = tok.strip()
                if tok.isdigit() and 1 <= int(tok) <= 12:
                    plist.append(int(tok))

            def _chk(col: int) -> bool:
                cw = self.tbl_teams.cellWidget(r, col)
                cb = cw.findChild(QCheckBox) if cw else None
                return bool(cb and cb.isChecked())

            teams.append(
                TeamSlot(
                    name=nm or f"队伍 {r + 1}",
                    players=plist,
                    allied=_chk(2),
                    allied_victory=_chk(3),
                    share_vision=_chk(4),
                    share_unit_control=_chk(5),
                    share_adv_control=_chk(6),
                )
            )

        return ProjectMeta(
            real_name=self.ed_real_name.text().strip() or self.cfg.map_name or "War3Py Map",
            version=self.ed_version.text().strip() or "1.0.000",
            auto_bump_version=self.chk_auto_bump.isChecked(),
            author=self.ed_author.text().strip() or "War3Py Studio",
            players=self.ed_players.text().strip() or "1-4",
            description=self.ed_desc.toPlainText().strip(),
            loading_mode=str(self.cmb_load_mode.currentData() or "default"),
            loading_index=int(self.cmb_campaign_ls.currentData() if self.cmb_campaign_ls.currentData() is not None else -1),
            loading_title=self.ed_load_title.text().strip(),
            loading_subtitle=self.ed_load_subtitle.text().strip(),
            loading_text=self.ed_load_text.toPlainText().strip(),
            loading_path=self.ed_load_path.text().strip(),
            custom_forces=self.chk_custom_forces.isChecked(),
            fixed_player_settings=self.chk_fixed_players.isChecked(),
            hide_minimap=self.chk_hide_minimap.isChecked(),
            masked_areas_partially_visible=self.chk_masked_vis.isChecked(),
            show_water_waves_cliff=self.chk_wave_cliff.isChecked(),
            show_water_waves_rolling=self.chk_wave_roll.isChecked(),
            use_item_classification=self.chk_item_cls.isChecked(),
            game_data_set=int(self.cmb_game_data.currentData() if self.cmb_game_data.currentData() is not None else 2),
            use_terrain_fog=self.chk_use_fog.isChecked(),
            fog_style=int(self.cmb_fog_style.currentData() or 0),
            fog_z_start=float(self.sp_fog_start.value()),
            fog_z_end=float(self.sp_fog_end.value()),
            fog_density=float(self.sp_fog_density.value()),
            fog_color=tuple(sp.value() for sp in self.sp_fog_rgba),  # type: ignore[arg-type]
            use_global_weather=self.chk_weather.isChecked(),
            global_weather=str(self.cmb_weather.currentData() or "RAhr"),
            use_custom_sound_env=self.chk_sound.isChecked(),
            sound_env=self.cmb_sound.currentText().strip(),
            use_custom_light_env=self.chk_light.isChecked(),
            light_env=str(self.cmb_light.currentData() or "L"),
            use_water_color=self.chk_water.isChecked(),
            water_color=tuple(sp.value() for sp in self.sp_water_rgba),  # type: ignore[arg-type]
            player_slots=players,
            team_slots=teams,
            use_custom_skin=self._meta.use_custom_skin,
            custom_skin=dict(self._meta.custom_skin),
        )

    def _on_save(self) -> None:
        if not self.cfg.project_dir:
            QMessageBox.warning(self, "未选择项目", "请先选择一个地图项目目录。")
            return
        meta = self._collect_meta()
        save_project_meta(self.cfg.project_path, meta)
        msg = apply_meta_to_lni(meta, self.cfg.map_lni_dir, include_version=False)
        self.on_log("OK", f"已保存 project.toml；{msg}")
        self.accept()
