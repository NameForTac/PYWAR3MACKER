import ctypes
import importlib.util
import math
import sys
import unittest
from pathlib import Path

MOD_PATH = Path(__file__).resolve().parents[1] / "tools" / "templates" / "project_base" / "utils" / "audio_client.py"


def _load_mod():
    spec = importlib.util.spec_from_file_location("audio_client_m105", MOD_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


class AudioClientTests(unittest.TestCase):
    def test_ctypes_stats_struct_and_cdecl_contract(self):
        mod = _load_mod()
        # Exact MSVC x86 layout verified against dumpbin: 56 bytes, offsets 0/4/8/12/32/40/48
        self.assertEqual(ctypes.sizeof(mod._CStats), 56)
        self.assertEqual(mod._CStats.active_voices.offset, 0)
        self.assertEqual(mod._CStats.bgm_voices.offset, 4)
        self.assertEqual(mod._CStats.using_null_device.offset, 8)
        self.assertEqual(mod._CStats.bus_gain.offset, 12)
        self.assertEqual(mod._CStats.mixed_frames.offset, 32)
        self.assertEqual(mod._CStats.vfs_read_bytes.offset, 40)
        self.assertEqual(mod._CStats.vfs_open_handles.offset, 48)
        src = MOD_PATH.read_text(encoding="utf-8")
        self.assertIn("ctypes.CDLL", src)
        self.assertNotIn("ctypes.WinDLL", src)
        # Negative uint32 values & embedded NUL paths must be sanitized safely
        cli = mod.create_audio_client(force_mock=True)
        self.assertEqual(cli.play_bgm("bad\x00.ogg"), -1)
        self.assertEqual(cli.play_2d(mod.BUS_SFX, "bad\x00.wav"), 0)
        self.assertEqual(cli.stop_voice(-1), -1)

    def test_mock_five_bus_bgm_3d_and_match_reset(self):
        mod = _load_mod()
        cli = mod.create_audio_client(force_mock=True)
        self.assertEqual(cli.set_bus_volume(mod.BUS_BGM, 1.5), 0)
        self.assertEqual(cli.get_bus_volume(mod.BUS_BGM), 1.5)
        self.assertEqual(cli.set_bus_volume(mod.BUS_SFX, 99.0), 0)
        self.assertEqual(cli.get_bus_volume(mod.BUS_SFX), 4.0)
        self.assertEqual(cli.set_bus_volume(mod.BUS_VOICE, math.nan), 0)
        self.assertEqual(cli.get_bus_volume(mod.BUS_VOICE), 0.0)
        self.assertEqual(cli.set_bus_volume(99, 1.0), -1)

        self.assertEqual(cli.play_bgm("music/battle.ogg", fade_in_ms=500, loop_start_ms=1000, loop_end_ms=60000), 0)
        v1 = cli.play_2d(mod.BUS_SFX, "sfx/hit.wav", 0.8, 0.9, 1.1, False)
        v2 = cli.play_3d(mod.BUS_AMBIENT, "amb/wind.ogg", 10.0, 20.0, 0.0, 5.0, 100.0, 0.7, 1.0, 1.0, True)
        self.assertTrue(v1 > 0 and v2 > 0)
        st = cli.get_stats()
        self.assertEqual(st.active_voices, 3)
        self.assertEqual(st.bgm_voices, 1)

        self.assertEqual(cli.stop_voice(v1), 0)
        self.assertEqual(cli.stop_voice(999999), -1)
        cli.stop_bgm(250)
        self.assertEqual(cli.get_stats().bgm_voices, 0)
        cli.reset_match()
        self.assertEqual(cli.get_stats().active_voices, 0)


if __name__ == "__main__":
    unittest.main()
