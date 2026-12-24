import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

STUDIO_ROOT = Path(__file__).resolve().parents[1]
if str(STUDIO_ROOT) not in sys.path:
    sys.path.insert(0, str(STUDIO_ROOT))

CLIENT_PATH = STUDIO_ROOT / "tools" / "templates" / "project_base" / "utils" / "sync_diag_client.py"


def _load_client():
    spec = importlib.util.spec_from_file_location("sync_diag_client_m303", CLIENT_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class DesyncDiffDiagnoserTests(unittest.TestCase):
    def _build_snapshot(
        self,
        *,
        start_tick: int = 0,
        frames: int = 50,
        extra_rng_tick: int = -1,
        diff_rng_val_tick: int = -1,
        extra_event_tick: int = -1,
        spatial_diff_tick: int = -1,
        game_ck_diff_tick: int = -1,
    ):
        mod = _load_client()
        c = mod.SyncDiagClient(offline=True)
        for t in range(start_tick, start_tick + frames):
            self.assertTrue(c.begin_frame(t, 777))
            rng_v = (t * 17 + 3) if t != diff_rng_val_tick else (t * 17 + 999)
            self.assertTrue(c.record_rng(rng_v))
            if t == extra_rng_tick:
                self.assertTrue(c.record_rng(9999))
                self.assertTrue(c.record_event("local_fx_rng", 1, 2, 3))
            if t == extra_event_tick:
                self.assertTrue(c.record_event("local_hover_write", 42, 0, 0))
            sp = 0x1122334455667788 if t != spatial_diff_tick else 0xDEADBEEF
            gc = 0xAABBCCDD if t != game_ck_diff_tick else 0x11111111
            self.assertGreater(c.end_frame(gc, sp), 0)
        return json.loads(c.export_snapshot())

    def test_sync_client_canonical_fnv_wraparound_sanitization_and_partial_bind(self):
        mod = _load_client()
        # 1. Canonical FNV-1a 64-bit golden vector check (0xCBF29CE484222325 offset basis)
        self.assertEqual(mod._FNV_OFFSET, 0xCBF29CE484222325)
        self.assertEqual(mod._fnv_bytes(mod._FNV_OFFSET, b"foobar"), 0x85944171F73967E8)

        # 2. Byte-level UTF-8 & NUL tag sanitization matching C exactly
        c = mod.SyncDiagClient(offline=True)
        self.assertTrue(c.begin_frame(1, 10))
        self.assertTrue(c.record_event('bad"tag\\x\n\x00hidden', 1, 2, 3))
        h1 = c.end_frame(5, 6)
        self.assertEqual(c.compare_peer_frame(1, h1), 1)
        self.assertEqual(c.compare_peer_frame(1, h1 ^ 1), 0)
        snap = json.loads(c.export_snapshot())
        self.assertEqual(snap["frames"][0]["events"][0]["tag"], "bad_tag_x_")
        self.assertIn("rng_hash64", snap["frames"][0])

        # 3. 300-frame ring wraparound + cumulative total_events parity
        c.reset_match()
        for t in range(300):
            self.assertTrue(c.begin_frame(t, 7))
            self.assertTrue(c.record_event("ev", t, 0, 0))
            self.assertGreater(c.end_frame(1, 2), 0)
        st = c.get_stats()
        self.assertEqual(st["frames_recorded"], 256)
        self.assertEqual(st["total_events"], 300)
        self.assertEqual(c.compare_peer_frame(10, 1), -1)

        # 4. Disabled mode + shutdown state reset
        c.set_enabled(False)
        self.assertFalse(c.begin_frame(999, 10))
        self.assertEqual(c.end_frame(5, 6), 0)
        c.set_enabled(True)
        c.compare_peer_frame(299, 0)
        self.assertTrue(c.divergence_detected)
        c.shutdown()
        self.assertFalse(c.divergence_detected)
        self.assertEqual(c.first_diverged_tick, 0)
        self.assertEqual(c.get_stats()["total_events"], 0)

        # 5. Partial-bind fallback must leave _live == False cleanly
        class _PartialDll:
            def mmr_sync_diag_init(self):
                return 1

        c2 = mod.SyncDiagClient(offline=True)
        c2._dll = _PartialDll()
        c2._bind_exports()
        self.assertFalse(c2.is_native)

    def test_diagnose_all_desync_categories_shifted_window_and_security_validation(self):
        from war3py_studio.core.desync_diagnoser import (
            _MAX_FRAMES_PER_SNAPSHOT,
            _MAX_SNAPSHOT_BYTES,
            diagnose_desync_snapshots,
            load_snapshot_file,
        )

        base = self._build_snapshot()
        # 1. Identical peers & empty frames
        ok = diagnose_desync_snapshots(base, self._build_snapshot())
        self.assertFalse(ok.diverged)
        self.assertEqual(ok.root_cause_category, "none")
        empty_ok = diagnose_desync_snapshots({"frames": []}, {"frames": []})
        self.assertFalse(empty_ok.diverged)

        # 2. Intentional local-branch RNG desync at tick 42
        rng_a = self._build_snapshot(extra_rng_tick=42)
        rep = diagnose_desync_snapshots(rng_a, base)
        self.assertTrue(rep.diverged)
        self.assertEqual(rep.first_diverged_tick, 42)
        self.assertEqual(rep.root_cause_category, "rng_stream_desync")
        self.assertEqual(rep.event_diff["peer_a"]["tag"], "local_fx_rng")
        self.assertEqual(len(rep.pre_divergence_context), 5)
        self.assertIn("第 42 帧", rep.to_markdown())

        # 3. Same rng_calls count but different rng_hash64 value at tick 19
        rep_val = diagnose_desync_snapshots(self._build_snapshot(diff_rng_val_tick=19), base)
        self.assertEqual(rep_val.first_diverged_tick, 19)
        self.assertEqual(rep_val.root_cause_category, "rng_stream_desync")

        # 4. Pure local event divergence at tick 17
        rep_ev = diagnose_desync_snapshots(self._build_snapshot(extra_event_tick=17), base)
        self.assertEqual(rep_ev.first_diverged_tick, 17)
        self.assertEqual(rep_ev.root_cause_category, "local_event_divergence")

        # 5. Pure spatial grid checksum desync at tick 25
        rep_sp = diagnose_desync_snapshots(self._build_snapshot(spatial_diff_tick=25), base)
        self.assertEqual(rep_sp.first_diverged_tick, 25)
        self.assertEqual(rep_sp.root_cause_category, "spatial_grid_desync")

        # 6. Tick 0 game checksum desync edge case
        rep_gc = diagnose_desync_snapshots(self._build_snapshot(game_ck_diff_tick=0), base)
        self.assertTrue(rep_gc.diverged)
        self.assertEqual(rep_gc.first_diverged_tick, 0)
        self.assertEqual(rep_gc.root_cause_category, "game_checksum_desync")

        # 7. Shifted 256-frame ring window (Host [64..319] vs Client [65..320]) must pinpoint real tick 300 desync!
        host_wrap = self._build_snapshot(start_tick=64, frames=256, extra_rng_tick=300)
        client_wrap = self._build_snapshot(start_tick=65, frames=256)
        rep_shift = diagnose_desync_snapshots(host_wrap, client_wrap)
        self.assertEqual(rep_shift.first_diverged_tick, 300)
        self.assertEqual(rep_shift.root_cause_category, "rng_stream_desync")

        # 8. Frame missing desync & combined_hash_mismatch & missing combined_hash64 must NEVER false-negative!
        rep_miss = diagnose_desync_snapshots(
            {"frames": [{"tick": 0, "combined_hash64": 1}]},
            {"frames": [{"tick": 0, "combined_hash64": 1}, {"tick": 1, "combined_hash64": 2}]},
        )
        self.assertEqual(rep_miss.root_cause_category, "frame_missing_desync")
        self.assertEqual(rep_miss.first_diverged_tick, 1)

        rep_ch = diagnose_desync_snapshots(
            {"frames": [{"tick": 5, "combined_hash64": 111}]},
            {"frames": [{"tick": 5, "combined_hash64": 222}]},
        )
        self.assertEqual(rep_ch.root_cause_category, "combined_hash_mismatch")

        rep_null_hash = diagnose_desync_snapshots(
            {"frames": [{"tick": 1, "rng_calls": 1, "spatial_checksum64": 100}]},
            {"frames": [{"tick": 1, "rng_calls": 999, "spatial_checksum64": 200}]},
        )
        self.assertTrue(rep_null_hash.diverged)
        self.assertEqual(rep_null_hash.root_cause_category, "rng_stream_desync")

        # 9. Malformed schemas & DoS rejection (bad types, >4096 frames, >16 MiB file)
        for bad in (
            {"frames": [123]},
            {"frames": [{"tick": "not_int"}]},
            {"frames": [{"tick": True}]},
            {"frames": [{"tick": 1, "events": None}]},
            {"frames": [{"tick": 1, "events": ["bad"]}]},
            {"frames": [{"tick": i, "combined_hash64": i} for i in range(_MAX_FRAMES_PER_SNAPSHOT + 1)]},
        ):
            with self.assertRaises(ValueError):
                diagnose_desync_snapshots(bad, {"frames": []})

        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "snap.json"
            p.write_text(json.dumps(rng_a), encoding="utf-8")
            self.assertEqual(len(load_snapshot_file(p)["frames"]), 50)
            huge = Path(td) / "huge.json"
            with huge.open("wb") as fp:
                fp.seek(_MAX_SNAPSHOT_BYTES + 16)
                fp.write(b" ")
            with self.assertRaises(ValueError):
                load_snapshot_file(huge)

    def test_qt_desync_diff_dialog_offscreen_bounded_and_safe(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        from war3py_studio.qt_ui.desync_diff_dialog import QtDesyncDiffDialog, _MAX_TABLE_ROWS

        app = QApplication.instance() or QApplication([])
        dlg = QtDesyncDiffDialog()
        try:
            a = self._build_snapshot(extra_rng_tick=42)
            b = self._build_snapshot()
            rep = dlg.load_snapshots(a, b)
            self.assertEqual(rep.first_diverged_tick, 42)
            self.assertIn("Tick=42", dlg.banner.text())
            self.assertEqual(dlg.table.rowCount(), 50)
            self.assertEqual(dlg.table.item(42, 5).text(), "DIFF")
            self.assertIn("local_fx_rng", dlg.event_diff_view.toPlainText())

            # Large snapshot (>512 frames) must clamp table rows to _MAX_TABLE_ROWS while keeping diverged tick visible
            big_a = {"frames": [{"tick": i, "combined_hash64": i + (1 if i == 900 else 0)} for i in range(1200)]}
            big_b = {"frames": [{"tick": i, "combined_hash64": i} for i in range(1200)]}
            rep_big = dlg.load_snapshots(big_a, big_b)
            self.assertEqual(rep_big.first_diverged_tick, 900)
            self.assertEqual(dlg.table.rowCount(), _MAX_TABLE_ROWS)

            # Malformed snapshot error must show warning without crashing and preserve prior valid report
            with tempfile.TemporaryDirectory() as td:
                bad_p = Path(td) / "bad.json"
                bad_p.write_text('{"frames":[123]}', encoding="utf-8")
                with mock.patch("war3py_studio.qt_ui.desync_diff_dialog.QFileDialog.getOpenFileName", return_value=(str(bad_p), "")), \
                     mock.patch("war3py_studio.qt_ui.desync_diff_dialog.QMessageBox.warning") as warn_mock:
                    dlg._pick_snapshot("a")
                    self.assertTrue(warn_mock.called)
                    self.assertEqual(dlg.report.first_diverged_tick, 900)
        finally:
            dlg.close()
            app.processEvents()
            self.assertEqual(dlg.table.rowCount(), 0)
            self.assertEqual(dlg.event_diff_view.toPlainText(), "")


if __name__ == "__main__":
    unittest.main()
