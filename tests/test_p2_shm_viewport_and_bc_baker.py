import base64
import io
import json
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
from threading import Barrier, Lock
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from war3py_studio.core import bc_texture_baker as baker
from war3py_studio.qt_ui import studio_viewport_core as viewport


class Mapping(bytearray):
    closed = False

    def close(self):
        self.closed = True


class TestViewport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.data = Mapping(4147328)
        self.now = 10000
        self.reader = viewport.Dx11LiveShmReader()
        self.reader._clock = lambda: self.now
        self.reader._open = Mock(return_value=self.data)
        self.bridge = Mock(connected=True, host="localhost")
        png = QBuffer()
        png.open(QIODevice.WriteOnly)
        image = QImage(1, 1, QImage.Format_RGBA8888)
        image.fill(0xff00ff00)
        self.assertTrue(image.save(png, "PNG"))
        self.frame = dict(ts_ms=1, png_base64=base64.b64encode(bytes(png.data())))
        self.bridge.get_dx11_preview_frame.return_value = self.frame
        self.host = viewport.Dx11LivePreviewHost(lambda: self.bridge, shm_reader=self.reader,
                                                 frame_size=(1100, 1))
        self.addCleanup(self.host.close)
        self.addCleanup(self.host.shutdown)
        self.host.show()
        self.write_frame(1)

    def write_frame(self, seq):
        slot = seq % 2
        struct.pack_into("<5I2i7Iq", self.data, 0, 0x31464C4D, 1, 960, 540, 2073600,
                         slot, seq, 1, 1, 8, 1 if slot else 2, 1, 1, 123, self.now)
        start = 128 + slot * 2073600
        self.data[start:start + 4] = bytes([3, 2, seq, 255] if slot else [seq, 2, 3, 255])

    def heartbeat(self):
        return struct.unpack_from("<q", self.data, 64)[0]

    def test_stream(self):
        self.assertEqual(self.host._timer.interval(), 16)
        with patch.object(viewport.time, "monotonic", side_effect=lambda: i / 60):
            for i in range(61):
                self.now = 10000 + round(i * 1000 / 60)
                self.write_frame(i + 1)
                self.host._tick()
                self.assertLessEqual(self.now - self.heartbeat(), 250)
                pixel = self.host._pixmap.toImage().pixelColor(0, 0)
                self.assertEqual(pixel.getRgb(), (i + 1, 2, 3, 255))
        self.assertEqual(struct.unpack_from("<II", self.data, 72), (960, 90))
        self.assertEqual(self.host.mode_badge.text(), "SHM 60Hz · 60.0 FPS")
        self.bridge.request_re_dx11_preview_frame.assert_not_called()
        self.host.shutdown()
        self.assertTrue(self.data.closed)
        self.assertEqual(self.heartbeat(), 0)
        self.assertFalse(self.host._timer.isActive())

    def test_hide(self):
        self.host._tick()
        self.host.hide()
        self.assertTrue(self.data.closed)
        self.assertEqual(self.heartbeat(), 0)

    def check_tcp(self):
        self.host._tick()
        self.assertEqual(self.host.mode_badge.text(), "TCP 15679 PNG (回退)")
        self.bridge.request_re_dx11_preview_frame.assert_called_once_with(1100, 1)
        self.frame["ts_ms"] += 1
        self.host._tick()
        self.assertFalse(self.host._capture_inflight)
        self.assertEqual(self.host._pixmap.toImage().pixelColor(0, 0).name(), "#00ff00")
        self.assertEqual(self.heartbeat(), 0)

    def test_shutdown_flag(self):
        self.host._tick()
        struct.pack_into("<I", self.data, 80, 1)
        self.check_tcp()
        self.assertTrue(self.data.closed)

    def test_stale(self):
        self.host._tick()
        self.now += 1501
        self.check_tcp()

    def test_slot_switch_during_copy(self):
        original = Mapping.__getitem__
        switches = iter([2, None, 4, 5])

        def copy_and_publish(data, key):
            pixels = original(data, key)
            seq = next(switches)
            if seq is not None:
                self.write_frame(seq)
            return pixels

        with patch.object(Mapping, "__getitem__", copy_and_publish):
            pixmap = self.reader.read(640, 480)
            self.assertEqual(pixmap.toImage().pixelColor(0, 0).red(), 2)
            self.write_frame(3)
            self.assertIsNone(self.reader.read(640, 480))
        self.assertEqual(self.reader.read(640, 480).toImage().pixelColor(0, 0).red(), 5)

    def test_remote(self):
        self.bridge.host = "192.0.2.1"
        self.check_tcp()
        self.reader._open.assert_not_called()

    def test_missing(self):
        self.reader._open.side_effect = OSError()
        self.check_tcp()

    def test_invalid_stride(self):
        struct.pack_into("<I", self.data, 36, 2073601)
        self.check_tcp()

    def test_injected_buffer(self):
        reader = viewport.Dx11LiveShmReader(buffer=self.data)
        reader._clock = lambda: self.now
        self.assertIsNotNone(reader.read(640, 480))
        self.assertIsNone(reader.read(640, 480))
        reader.close()
        self.assertFalse(self.data.closed)
        self.assertEqual(self.heartbeat(), 0)


class TestBaker(unittest.TestCase):
    def header(self, fmt):
        data = bytearray(148)
        struct.pack_into("<4s4I", data, 0, b"DDS ", 124, 0, 32, 64)
        struct.pack_into("<I", data, 28, 2)
        struct.pack_into("<II4s", data, 76, 32, 4, b"DX10")
        struct.pack_into("<5I", data, 128, fmt, 3, 0, 1, 0)
        return data

    def inspect(self, data):
        with patch.object(Path, "open", return_value=io.BytesIO(data)):
            return baker.inspect_dds_header(Path("test.dds"))

    def test_protected_sources(self):
        names = ("ui/btn.png", "ReplaceableTextures/CommandButtons/BTN.blp",
                 "d4_pbr/d4_world_splat.png", "war3mapPreview.tga", "mmr_boot.tga",
                 "LoadingScreen.png", "models/UI/card.jpg")
        self.assertFalse(baker.is_protected_bc_source("gui/building.png"))
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp)
            for name in names:
                self.assertTrue(baker.is_protected_bc_source(name.upper().replace("/", "\\")))
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).touch()
            result = baker.auto_bake_project_textures_incremental(root)
            self.assertEqual(result["protected_skipped"], len(names))
            self.assertTrue(result["skipped_no_work"])
            run.assert_not_called()

    def test_parallel_groups(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp)
            exe = root / "mock-tool"
            for name in ("a.png", "a.tga", "b.jpg", exe.name):
                (root / name).touch()
            gate, lock = Barrier(2), Lock()
            active, seen = set(), set()

            def cook(cmd, **kwargs):
                dst = Path(cmd[4])
                with lock:
                    self.assertNotIn(dst, active)
                    active.add(dst)
                    first = dst not in seen
                    seen.add(dst)
                if first:
                    gate.wait(timeout=5)
                dst.write_bytes(self.header(98))
                with lock:
                    active.remove(dst)
                return Mock(returncode=0)

            run.side_effect = cook
            result = baker.auto_bake_project_textures_incremental(root, threads=3, exe_path=exe)
            self.assertEqual((result["baked_count"], len(seen)), (3, 2))

    def test_manifest_cleanup(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            base = Path(tmp)
            root, resource = base / "assets", base / "resource"
            root.mkdir()
            resource.mkdir()
            manifest = base / ".w3pack_cache/bc_bake_manifest.json"
            src, dst = root / "stone.png", root / "stone.dds"
            src.touch()
            exe = base / "mock-tool"
            exe.touch()
            data = self.header(98)

            def cook(cmd, **kwargs):
                Path(cmd[4]).write_bytes(data)
                return Mock(returncode=0)

            run.side_effect = cook
            bake = baker.auto_bake_project_textures_incremental
            bake(root, exe_path=exe)
            self.assertEqual(bake(root, manifest_path=manifest)["up_to_date_count"], 1)
            doc = json.loads(manifest.read_text())
            self.assertEqual(doc["entries"], {"stone.dds": "stone.png"})
            doc["entries"].update({"../outside.dds": "../outside.png", "wrong.dds": "gone.png"})
            manifest.write_text(json.dumps(doc))
            safe = [base / "outside.dds", root / "custom_user.dds", root / "wrong.dds"]
            for p in [*safe, resource / dst.name]:
                p.write_bytes(data)
            src.unlink()
            other = src.with_suffix(".jpg")
            other.touch()
            self.assertFalse(baker.prune_orphan_baked_dds(root, manifest)["orphans"])
            other.unlink()
            preview = baker.prune_orphan_baked_dds(root, manifest, dry_run=True)
            self.assertEqual(preview["orphans"], ["stone.dds"])
            self.assertTrue(dst.exists())
            report = bake(root, manifest_path=manifest, prune_orphans=True, resource_dir=resource)
            self.assertEqual(report["orphans_removed"], 2)
            self.assertEqual(report["orphans_freed_bytes"], 2 * len(data))
            self.assertFalse(dst.exists() or (resource / dst.name).exists())
            self.assertNotIn(dst.name, json.loads(manifest.read_text())["entries"])
            for p in safe:
                self.assertEqual(p.read_bytes(), data)

    def test_incremental_and_rollback(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp).resolve()
            exe = root / "mock-tool"
            exe.touch()
            src = root / "a.png"
            src.touch()
            (root / "b.jpeg").touch()
            dst = src.with_suffix(".dds")

            def cook(cmd, **kwargs):
                self.assertFalse(kwargs["shell"])
                self.assertEqual(cmd[1::2], ["--in", "--out", "--max-dim"])
                Path(cmd[4]).write_bytes(self.header(98))
                return Mock(returncode=0)

            run.side_effect = cook
            bake = baker.auto_bake_project_textures_incremental
            self.assertEqual(bake(root, exe_path=exe)["baked_count"], 2)
            run.reset_mock()
            result = bake(root, exe_path=root / "missing")
            self.assertTrue(result["skipped_no_work"])
            self.assertEqual(result["up_to_date_count"], 2)
            run.assert_not_called()
            later = dst.stat().st_mtime_ns + 1_000_000_000
            os.utime(src, ns=(later, later))
            self.assertEqual(bake(root, exe_path=exe)["baked_count"], 1)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][2], str(src))
            dst.write_bytes(b"bad")
            os.utime(src, ns=(later - 2_000_000_000,) * 2)

            def corrupt(cmd, **kwargs):
                dst.write_bytes(b"bad")
                return Mock(returncode=1)

            run.side_effect = corrupt
            result = bake(root, exe_path=exe)
            self.assertEqual(result["failed_count"], 1)
            self.assertEqual(result["invalid_dds"], ["a.dds"])
            self.assertFalse(dst.exists())
            self.assertTrue(src.exists())

    def test_glb_companions(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp).resolve()
            src = root / "hero.glb"
            src.touch()
            exe = root / "mock-tool"
            exe.touch()
            dst = root / "hero_img0.dds"
            old = root / "hero_img1.dds"

            def cook(cmd, **kw):
                self.assertEqual(cmd, [str(exe), "--glb", str(src), "--out-dir", str(root),
                                       "--max-dim", "1024"])
                self.assertFalse(dst.exists() or old.exists())
                dst.write_bytes(self.header(83))
                return Mock(returncode=0)

            run.side_effect = cook
            bake = baker.auto_bake_project_textures_incremental
            self.assertEqual(bake(root, exe_path=exe)["baked_count"], 1)
            self.assertTrue(bake(root)["skipped_no_work"])
            old.write_bytes(b"bad")
            self.assertEqual(bake(root, exe_path=exe)["baked_count"], 1)
            self.assertEqual(run.call_count, 2)

    def test_glb_manifest_tracks_missing_and_retired_images(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp) / "assets"
            root.mkdir()
            manifest = root.parent / "manifest.json"
            exe = root / "mock-tool"
            exe.touch()
            (root / "hero.glb").touch()
            images = [root / f"hero_img{i}.dds" for i in range(2)]

            def cook(cmd, **kwargs):
                for image in images:
                    image.write_bytes(self.header(83))
                return Mock(returncode=0)

            run.side_effect = cook
            bake = baker.auto_bake_project_textures_incremental
            bake(root, exe_path=exe, manifest_path=manifest)
            images.pop().unlink()
            bake(root, exe_path=exe, manifest_path=manifest)
            self.assertEqual(run.call_count, 2)
            self.assertEqual(json.loads(manifest.read_text())["entries"], {"hero_img0.dds": "hero.glb"})

    def test_glb_without_images_preserves_unrelated_dds(self):
        with TemporaryDirectory() as tmp, patch.object(baker.subprocess, "run") as run:
            root = Path(tmp)
            exe = root / "mock-tool"
            exe.touch()
            (root / "hero.glb").touch()
            custom = root / "hero_img_notes.dds"
            custom.write_bytes(b"user")
            run.return_value = Mock(returncode=0)
            report = baker.auto_bake_project_textures_incremental(root, exe_path=exe)
            self.assertEqual((report["failed_count"], report["baked_count"]), (0, 0))
            self.assertEqual(custom.read_bytes(), b"user")

    def test_dds_sync_and_imports(self):
        from war3py_studio.config import StudioConfig
        from war3py_studio.runner import _sync_baked_dds_to_lni, _parse_imp_ini_entries

        with TemporaryDirectory() as tmp:
            cfg = StudioConfig(project_dir=tmp, map_name="test")
            for rel in ("vfx/a.dds", "models/b.dds", "ui/c.dds", "models/bad.dds"):
                src = Path(tmp) / "assets" / rel
                src.parent.mkdir(parents=True, exist_ok=True)
                src.write_bytes(b"bad" if "bad" in rel else self.header(80))
            self.assertEqual(_sync_baked_dds_to_lni(cfg, Mock()), 2)
            self.assertEqual(_sync_baked_dds_to_lni(cfg, Mock()), 0)
            imp = cfg.map_lni_dir / "table/imp.ini"
            self.assertCountEqual(_parse_imp_ini_entries(imp.read_text(encoding="utf-8")),
                                  ["vfx\\a.dds", "models\\b.dds"])

    def test_bc_config(self):
        from war3py_studio.config import StudioConfig, load_config, save_config

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "workspaces.toml"
            for enabled in (False, True):
                save_config(StudioConfig(auto_bc_bake_on_pack=enabled,
                                         bc_replace_source_on_pack=not enabled), path)
                cfg = load_config(path)
                self.assertIs(cfg.auto_bc_bake_on_pack, enabled)
                self.assertIs(cfg.bc_replace_source_on_pack, not enabled)
            path.write_text('auto_bc_bake_on_pack = "false"', encoding="utf-8")
            cfg = load_config(path)
            self.assertTrue(cfg.auto_bc_bake_on_pack and cfg.bc_replace_source_on_pack)

    def test_formats(self):
        for fmt, name in ((98, "BC7"), (83, "BC5"), (80, "BC4")):
            result = self.inspect(self.header(fmt))
            self.assertEqual(result["format_name"], name)
            self.assertEqual(result["dxgi_format"], fmt)
            self.assertEqual(result["uncompressed_rgba_bytes"], 10240)
            self.assertAlmostEqual(result["compression_ratio"], 10240 / 148)
        legacy = self.header(0)[:128]
        legacy[84:88] = b"DXT5"
        self.assertEqual(self.inspect(legacy)["format_name"], "BC3")

    def test_invalid_headers(self):
        for data in (bytes(148), self.header(98)[:127], self.header(98)[:147]):
            with self.assertRaises(ValueError):
                self.inspect(data)

    def test_invalid_args(self):
        for options in (dict(max_dim=0), dict(max_dim=True), dict(threads=-1),
                        dict(timeout_sec=float("nan")), dict(timeout_sec=0), dict(skip_existing=1)):
            with self.assertRaises(ValueError):
                baker.bake_project_textures(Path("."), **options)

    def test_command(self):
        root = Path(__file__).parent
        exe = root / "mock cook.exe"
        output = root / "result.dds"
        with (patch.object(Path, "is_file", return_value=True),
              patch.object(Path, "resolve", lambda path: path),
              patch.object(Path, "is_dir", return_value=True),
              patch.object(baker, "_snapshot", side_effect=[{}, {output: (1, 148)}]),
              patch.object(Path, "open", return_value=io.BytesIO(self.header(98))),
              patch.object(baker.subprocess, "run") as run):
            run.return_value = Mock(returncode=0, stdout="ok", stderr="")
            result = baker.bake_project_textures(root, exe_path=exe, threads=2)
        self.assertFalse(run.call_args.kwargs["shell"])
        self.assertEqual(run.call_args.args[0], [str(exe), "--dir", str(root), "--max-dim",
                                                "1024", "--skip-existing", "--threads", "2"])
        self.assertEqual(result["baked_count"], 1)
        self.assertEqual(result["dds_bytes"], 148)
        self.assertEqual(result["exit_code"], 0)
