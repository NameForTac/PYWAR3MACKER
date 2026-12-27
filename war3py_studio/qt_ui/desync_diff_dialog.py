"""M3-03: Qt6 PySide6 Multiplayer Desync Diff Diagnostic Panel."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Union

from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDialog,
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

from ..core.desync_diagnoser import (
    DesyncDiffReport,
    _frames_match,
    diagnose_desync_snapshots,
    load_snapshot_file,
    normalize_snapshot,
    verify_render_only_isolation,
)

_MAX_TABLE_ROWS = 512
_MAX_DIFF_VIEW_CHARS = 65536

_TIMELINE_LABELS_ZH = {
    "rng_drift": "RNG 漂移",
    "handle_mismatch": "句柄不一致",
    "local_player_side_effect": "本地玩家副作用",
    "render_only_ok": "渲染侧 OK",
    "frame_missing": "帧缺失",
    "state_hash_mismatch": "状态哈希不一致",
    "sync_ok": "同步一致",
}


class QtDesyncDiffDialog(QDialog):
    """Side-by-side Host vs Client sync-frame & event diff diagnoser dialog."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("联机异步 Diff 诊断（Desync Diagnoser）")
        self.resize(920, 620)
        self.report: Optional[DesyncDiffReport] = None
        self._peer_a: Optional[Dict[str, Any]] = None
        self._peer_b: Optional[Dict[str, Any]] = None

        root = QVBoxLayout(self)
        self.banner = QLabel("请加载 Host 与 Client 的同步快照 JSON，定位首个异步帧。")
        self.banner.setWordWrap(True)
        root.addWidget(self.banner)

        btn_row = QHBoxLayout()
        self.load_a_btn = QPushButton("加载 Host 快照 JSON")
        self.load_b_btn = QPushButton("加载 Client 快照 JSON")
        self.export_md_btn = QPushButton("导出 Markdown 报告")
        self.export_json_btn = QPushButton("导出 JSON 报告")
        for b in (self.load_a_btn, self.load_b_btn, self.export_md_btn, self.export_json_btn):
            btn_row.addWidget(b)
        root.addLayout(btn_row)

        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([
            "Tick", "Host Hash64", "Client Hash64", "RNG Calls (A/B)", "Spatial CK (A/B)", "状态", "分类",
        ])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        root.addWidget(self.table, stretch=3)

        self.event_diff_view = QPlainTextEdit()
        self.event_diff_view.setReadOnly(True)
        root.addWidget(self.event_diff_view, stretch=2)

        # Bound slot methods (no lambda closures capturing self -> zero PySide6 ref cycles).
        self.load_a_btn.clicked.connect(self._on_pick_host)
        self.load_b_btn.clicked.connect(self._on_pick_client)
        self.export_md_btn.clicked.connect(self._on_export_md)
        self.export_json_btn.clicked.connect(self._on_export_json)

    def _on_pick_host(self) -> None:
        self._pick_snapshot("a")

    def _on_pick_client(self) -> None:
        self._pick_snapshot("b")

    def _on_export_md(self) -> None:
        self._export_report("md")

    def _on_export_json(self) -> None:
        self._export_report("json")

    def _pick_snapshot(self, side: str) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择同步快照 JSON", filter="JSON (*.json)")
        if not path:
            return
        try:
            data = load_snapshot_file(path)
            cand_a = data if side == "a" else self._peer_a
            cand_b = data if side == "b" else self._peer_b
            if cand_a is not None and cand_b is not None:
                self.load_snapshots(cand_a, cand_b)
            else:
                if side == "a":
                    self._peer_a = data
                    self.banner.setText(
                        f"已加载 Host 快照（{len(data['frames'])} 帧），请继续加载 Client 快照 JSON。"
                    )
                else:
                    self._peer_b = data
                    self.banner.setText(
                        f"已加载 Client 快照（{len(data['frames'])} 帧），请继续加载 Host 快照 JSON。"
                    )
        except Exception as exc:
            QMessageBox.warning(self, "快照加载或比对失败", str(exc))

    def _select_display_ticks(self, ticks: List[int], focus_tick: Optional[int]) -> List[int]:
        if len(ticks) <= _MAX_TABLE_ROWS:
            return ticks
        if focus_tick is not None and focus_tick in ticks:
            idx = ticks.index(focus_tick)
            half = _MAX_TABLE_ROWS // 2
            start = max(0, min(idx - half, len(ticks) - _MAX_TABLE_ROWS))
            return ticks[start : start + _MAX_TABLE_ROWS]
        return ticks[:_MAX_TABLE_ROWS]

    def load_snapshots(
        self,
        peer_a: Union[str, bytes, bytearray, Dict[str, Any]],
        peer_b: Union[str, bytes, bytearray, Dict[str, Any]],
    ) -> DesyncDiffReport:
        # Validate & diagnose BEFORE committing internal state.
        norm_a = normalize_snapshot(peer_a)
        norm_b = normalize_snapshot(peer_b)
        r = diagnose_desync_snapshots(norm_a, norm_b)
        self._peer_a = norm_a
        self._peer_b = norm_b
        self.report = r

        isolation = (
            r.render_only_isolation
            if isinstance(r.render_only_isolation, dict) and r.render_only_isolation
            else {
                "ok": verify_render_only_isolation(norm_a)["ok"]
                and verify_render_only_isolation(norm_b)["ok"]
            }
        )
        badge = "渲染侧 OK" if isolation.get("ok") else "渲染侧隔离待核查"
        mode3_summary = {
            key: isolation[key]
            for key in (
                "badge",
                "bypass_mode",
                "logic_state_writes",
                "shm_frames_published",
                "simulation_mutation",
            )
            if key in isolation
        }
        if mode3_summary:
            badge += f" / Mode 3 {mode3_summary.get('badge') or mode3_summary.get('bypass_mode') or '已采集'}"
        prefix = f"[异步分叉 Tick={r.first_diverged_tick}] " if r.diverged else "[同步一致] "
        self.banner.setText(f"{prefix}{badge}｜{r.root_cause_summary_zh}")
        self.banner.setStyleSheet(
            "font-weight:bold; padding:6px; color:#ffffff; background:#b00020;"
            if r.diverged
            else "font-weight:bold; padding:6px; color:#ffffff; background:#1b5e20;"
        )

        am = {int(f["tick"]): f for f in norm_a["frames"]}
        bm = {int(f["tick"]): f for f in norm_b["frames"]}
        all_ticks = sorted(set(am.keys()) | set(bm.keys()))
        ticks = self._select_display_ticks(all_ticks, r.first_diverged_tick)
        hl_color = QColor("#ffcccc")

        self.table.setUpdatesEnabled(False)
        try:
            self.table.clearContents()
            self.table.setRowCount(len(ticks))
            timeline_by_tick = {entry["tick"]: entry for entry in r.timeline_diff}
            for row_idx, tick in enumerate(ticks):
                fa = am.get(tick)
                fb = bm.get(tick)
                ha = fa.get("combined_hash64") if fa is not None else "-"
                hb = fb.get("combined_hash64") if fb is not None else "-"
                ra = fa.get("rng_calls", "-") if fa is not None else "-"
                rb = fb.get("rng_calls", "-") if fb is not None else "-"
                sa = fa.get("spatial_checksum64", "-") if fa is not None else "-"
                sb = fb.get("spatial_checksum64", "-") if fb is not None else "-"
                timeline_entry = timeline_by_tick.get(tick, {})
                category = timeline_entry.get("category", "frame_missing")
                status = (
                    "RENDER-ONLY OK"
                    if category == "render_only_ok"
                    else "OK" if (fa is not None and fb is not None and _frames_match(fa, fb)) else "DIFF"
                )
                vals = [
                    str(tick), str(ha), str(hb), f"{ra} / {rb}", f"{sa} / {sb}",
                    status, _TIMELINE_LABELS_ZH.get(category, category),
                ]
                for col_idx, text in enumerate(vals):
                    item = QTableWidgetItem(text)
                    if r.diverged and tick == r.first_diverged_tick:
                        item.setBackground(hl_color)
                        item.setForeground(QColor("#000000"))
                    self.table.setItem(row_idx, col_idx, item)
        finally:
            self.table.setUpdatesEnabled(True)

        diff_text = json.dumps(
            {
                "root_cause_category": r.root_cause_category,
                "first_diverged_tick": r.first_diverged_tick,
                "first_diverged_event_index": r.first_diverged_event_index,
                "event_diff": r.event_diff,
                "render_only_isolation": r.render_only_isolation,
                "mode3_telemetry": mode3_summary,
                "timeline_diff": [
                    {"tick": entry["tick"], "category": entry["category"]}
                    for entry in r.timeline_diff
                ],
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        )
        if len(diff_text) > _MAX_DIFF_VIEW_CHARS:
            diff_text = diff_text[:_MAX_DIFF_VIEW_CHARS] + "\n... [truncated for UI responsiveness]"
        self.event_diff_view.setPlainText(diff_text)
        return r

    def _export_report(self, fmt: str) -> None:
        if not self.report:
            return
        flt = "Markdown (*.md)" if fmt == "md" else "JSON (*.json)"
        path, _ = QFileDialog.getSaveFileName(self, "导出诊断报告", filter=flt)
        if not path:
            return
        try:
            text = (
                self.report.to_markdown()
                if fmt == "md"
                else json.dumps(self.report.to_dict(), ensure_ascii=False, indent=2, default=str)
            )
            with open(path, "w", encoding="utf-8") as fp:
                fp.write(text)
        except (OSError, TypeError, ValueError, OverflowError) as exc:
            QMessageBox.warning(self, "导出报告失败", str(exc))

    def closeEvent(self, event) -> None:
        self._peer_a = None
        self._peer_b = None
        self.report = None
        self.table.clearContents()
        self.table.setRowCount(0)
        self.event_diff_view.clear()
        event.accept()
