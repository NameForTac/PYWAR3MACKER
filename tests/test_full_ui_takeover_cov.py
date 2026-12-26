import json
import math
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE_ROOT = ROOT / "tools" / "templates" / "project_base"
sys.path.insert(0, str(TEMPLATE_ROOT))

import game_ui.imgui_system_menus as menus  # noqa: E402
from war3py_studio.core.render_preset_library import (  # noqa: E402
    HARDWARE_TIERS,
    VRAM_BUDGETS_MIB,
)


class FakeOverlay:
    def __init__(self):
        self.windows = {}
        self.set_calls = []
        self.removed = []
        self.flush_count = 0
        self.is_loaded = False

    def set_window(self, window_id, spec):
        self.set_calls.append((window_id, spec))
        self.windows[window_id] = spec

    def remove_window(self, window_id):
        self.removed.append(window_id)
        self.windows.pop(window_id, None)

    def flush(self):
        self.flush_count += 1

    def get_perf_stats(self):
        return {"fps": 60.0, "working_set_kb": 1024.0}

    def set_world_wheel_capture(self, _enabled):
        pass

    def set_space_focus_enabled(self, _enabled):
        pass

    def set_cursor(self, *_args, **_kwargs):
        pass

    def set_input_guard_rects(self, _rects):
        pass

    def submit_minimap_dots_bin(self, _dots):
        pass

    def set_minimap_camera(self, *_args):
        pass

    def on_action(self, *_args):
        pass

    def off_action(self, *_args):
        pass

    def shutdown(self):
        pass


class FakeHUD:
    destroyed = False
    _active_unit = None
    _hero = None
    cast_controller = None
    build_controller = None


class Harness(menus.ImGuiSystemMenusMixin):
    WIN_SYS_MENU = "ig_sys_menu"
    WIN_SYS_CONFIRM = "ig_sys_confirm"
    WIN_MSG_LOG = "ig_msg_log"
    WIN_QUEST_LOG = "ig_quest_log"

    def __init__(self, overlay):
        self._hud = FakeHUD()
        self._destroyed = False
        self._sys_menu_open = False
        self._sys_menu_tab = "display"
        self._sys_confirm_action = None
        self._game_paused_by_menu = False
        self._last_sys_menu_sig = None
        self._last_quest_sig = None
        self._last_msg_log_sig = None
        self._msg_log_open = False
        self._msg_log_filter = "\u5168\u90e8"
        self._last_msg_log_ver = -1
        self._quest_log_open = False
        self._quest_log_tab = "goal"
        self._quest_open_ids = None
        self._esc_closers = []
        self._cfg_reset_ver = 0
        self._cfg_cam_dist = 1650.0
        self._cfg_wheel_height = True
        self._cfg_lock_camera = False
        self._cfg_space_focus = True
        self._cfg_cast_indicator = True
        self._cfg_music_enabled = True
        self._cfg_sfx_enabled = True
        self._cfg_music_vol = 80.0
        self._cfg_sfx_vol = 100.0
        self._cfg_muted = False
        self._cfg_overhead_bars = True
        self._cfg_floating_text = True
        self._cfg_custom_cursor = True
        for key, value in menus._GRAPHICS_DEFAULTS.items():
            setattr(self, key, value)
        menus.imgui_overlay = overlay
        menus.in_war3 = lambda: False


class FullUITakeoverTests(unittest.TestCase):
    def setUp(self):
        self._old_overlay = menus.imgui_overlay
        self._old_in_war3 = menus.in_war3
        self.addCleanup(setattr, menus, "imgui_overlay", self._old_overlay)
        self.addCleanup(setattr, menus, "in_war3", self._old_in_war3)
        self.overlay = FakeOverlay()
        self.h = Harness(self.overlay)

    def test_f9_f10_f12_are_mutually_exclusive(self):
        self.h.toggle_quest_log()
        self.assertTrue(self.h._quest_log_open)
        self.h.toggle_message_log()
        self.assertFalse(self.h._quest_log_open)
        self.assertTrue(self.h._msg_log_open)
        self.h.toggle_system_menu()
        self.assertFalse(self.h._msg_log_open)
        self.assertTrue(self.h._sys_menu_open)
        self.assertTrue(self.h._game_paused_by_menu)

    def test_pause_resume_and_esc_modal_priority(self):
        self.h.set_system_menu_open(True)
        self.h._on_sys_action("sys:leave_match")
        self.assertEqual(self.h._sys_confirm_action, "leave_match")
        self.h._on_sys_action("sys:esc_close")
        self.assertIsNone(self.h._sys_confirm_action)
        self.assertTrue(self.h._sys_menu_open)
        self.h._on_sys_action("sys:esc_close")
        self.assertFalse(self.h._sys_menu_open)
        self.assertFalse(self.h._game_paused_by_menu)

    def test_exit_match_and_quit_confirm_cancel_branches(self):
        called = []
        self.h._leave_current_match = lambda: called.append("leave")
        self.h._quit_war3_process = lambda: called.append("quit")
        self.h.set_system_menu_open(True)
        self.h._on_sys_action("sys:leave_match")
        self.h._on_sys_action("sys:confirm_cancel")
        self.assertEqual(called, [])
        self.h._on_sys_action("sys:leave_match")
        self.h._on_sys_action("sys:confirm_ok")
        self.assertEqual(called, ["leave"])
        self.h.set_system_menu_open(True)
        self.h._on_sys_action("sys:quit_war3")
        self.h._on_sys_action("sys:confirm_cancel")
        self.assertEqual(called, ["leave"])
        self.h._on_sys_action("sys:quit_war3")
        self.h._on_sys_action("sys:confirm_ok")
        self.assertEqual(called, ["leave", "quit"])

    def test_graphics_and_audio_values_clamp_nonfinite_and_bounds(self):
        self.h._on_sys_action("sys:cfg_music:nan")
        self.h._on_sys_action("sys:cfg_sfx:inf")
        self.assertTrue(math.isfinite(self.h._cfg_music_vol))
        self.assertTrue(math.isfinite(self.h._cfg_sfx_vol))
        events = {
            "sys:cfg_render_mode:999": ("_cfg_render_mode", 2),
            "sys:cfg_lut_preset:-9": ("_cfg_lut_preset", 0),
            "sys:cfg_lut_strength:nan": ("_cfg_lut_strength", 28),
            "sys:cfg_aa_strength:inf": ("_cfg_aa_strength", 50),
            "sys:cfg_shadow_quality:-1": ("_cfg_shadow_quality", 0),
            "sys:cfg_volumetric_light:999": ("_cfg_volumetric_light", 100),
            "sys:cfg_water_reflection:nan": ("_cfg_water_reflection", 50),
            "sys:cfg_split_compare:2": ("_cfg_split_compare", 1.0),
            "sys:cfg_vfx_tier:-4": ("_cfg_vfx_tier", 0),
        }
        for event, (field, expected) in events.items():
            self.h._on_sys_action(event)
            self.assertEqual(getattr(self.h, field), expected, event)
        cfg = self.h._graphics_config()
        self.assertTrue(all(math.isfinite(float(v)) for v in cfg.values() if isinstance(v, (int, float))))

    def test_five_hardware_tiers_have_monotone_vram_controls(self):
        expected_ceilings = {0: 0, 1: 8, 2: 24, 3: 48, 4: 80}
        profiles = {
            int(profile["value"]): profile
            for profile in HARDWARE_TIERS.values()
            if "vram_budget_mib" in profile
        }
        self.assertEqual(set(profiles), set(expected_ceilings))
        previous = -1
        for tier in range(5):
            profile = profiles[tier]
            budget = int(profile["vram_budget_mib"])
            self.assertEqual(
                VRAM_BUDGETS_MIB[
                    next(name for name, item in HARDWARE_TIERS.items()
                         if int(item["value"]) == tier)
                ],
                budget,
            )
            self.assertGreaterEqual(budget, previous)
            self.assertLessEqual(budget, expected_ceilings[tier])
            previous = budget

    def test_tier0_safe_passthrough_keeps_ui_takeover_usable(self):
        from utils.modern_fx_client import ModernFxClient

        client = ModernFxClient(offline=True)
        self.assertEqual(client.get_takeover_mode(), 0)
        self.assertEqual(client.get_stats()["fallback_mode"], 0)
        self.h.toggle_quest_log()
        self.assertTrue(self.h._quest_log_open)
        self.h.toggle_system_menu()
        self.assertTrue(self.h._sys_menu_open)
        self.assertFalse(self.h._quest_log_open)

    def test_steady_state_dirty_snapshots_skip_window_submission(self):
        self.h.set_system_menu_open(True)
        after_open = len(self.overlay.set_calls)
        self.h._sync_system_menu()
        self.assertEqual(len(self.overlay.set_calls), after_open)
        self.h.set_system_menu_open(False)
        self.h.set_message_log_open(True)
        after_log = len(self.overlay.set_calls)
        self.h._sync_message_log()
        self.assertEqual(len(self.overlay.set_calls), after_log)
        self.h.set_message_log_open(False)
        self.h.set_quest_log_open(True)
        after_quest = len(self.overlay.set_calls)
        self.h._sync_quest_log(refresh=True)
        self.assertEqual(len(self.overlay.set_calls), after_quest)

    def test_modal_layout_cannot_disable_caller_lock(self):
        from ui.u18_layout_binding import UILayoutBindingRegistry

        for name, widget_id in (("09_sys_f9_quest.ui.json", "ig_quest_log"),
                                ("10_sys_f10_menu.ui.json", "ig_sys_menu"),
                                ("11_sys_f12_log.ui.json", "ig_msg_log")):
            doc = json.loads((TEMPLATE_ROOT / "ui_layouts" / name).read_text(encoding="utf-8"))
            root = next(widget for widget in doc["widgets"] if widget.get("id") == widget_id)
            self.assertTrue(root["props"]["modal_dim"])

        registry = UILayoutBindingRegistry()
        registry.get_binding = lambda _key: SimpleNamespace(
            layout_id="test", rect=(0.0, 0.0, 100.0, 100.0), anchor="top_left",
            visible=True, props={"modal_dim": False}, children_by_id={}, child_local_rects={}
        )
        result = registry.apply_to_window("test", {"modal_dim": True})
        self.assertTrue(result["modal_dim"])

    def test_confirmation_locks_f9_f10_f12_switching(self):
        self.h.set_system_menu_open(True)
        self.h._on_sys_action("sys:leave_match")
        self.h._on_sys_action("sys:toggle_quest")
        self.h._on_sys_action("sys:toggle_log")
        self.h._on_sys_action("sys:toggle_menu")
        self.assertEqual(self.h._sys_confirm_action, "leave_match")
        self.assertTrue(self.h._sys_menu_open)
        self.assertFalse(self.h._quest_log_open)
        self.assertFalse(self.h._msg_log_open)

    def test_takeover_mode_uses_separate_runtime_setters(self):
        import utils.studio_bridge as bridge

        calls = []
        def runtime_functions(*names):
            def setter(value):
                calls.append((names, value))
                return True
            return [setter]

        with patch.object(bridge, "_runtime_functions", side_effect=runtime_functions), \
             patch.object(bridge, "_broadcast"):
            bridge._handle_takeover_mode_set({
                "mode": 2, "split_compare_x": 0.5, "intz_depth_capture": True,
            })
        self.assertEqual([value for _names, value in calls], [2, 0.5, True])
        self.assertIn("set_takeover_mode", calls[0][0])
        self.assertIn("set_split_compare", calls[1][0])
        self.assertIn("set_depth_capture_enabled", calls[2][0])

    def test_namespaced_render_and_vfx_routes_dispatch(self):
        import utils.studio_bridge as bridge

        with patch.object(bridge, "_handle_v050_render_config_set") as render_handler, \
             patch.object(bridge, "_handle_vfx_test_trigger") as vfx_handler, \
             patch.object(bridge, "_broadcast"):
            bridge._handle_render_vfx_command({"type": "render.lut.set", "preset": 2})
            bridge._handle_render_vfx_command({"type": "vfx.preview", "preset": "meteor_burst_v2"})
        render_handler.assert_called_once()
        vfx_handler.assert_called_once()

    def test_single_player_scan_covers_all_twelve_slots_and_rejects_bool_ids(self):
        class ActivePlayer:
            def is_user(self):
                return True
            def is_playing(self):
                return True

        seen = []
        def player_factory(pid):
            seen.append(pid)
            return ActivePlayer()
        with patch.object(menus, "in_war3", lambda: True), patch.object(menus, "cj", object()), \
             patch.object(menus, "Player", side_effect=player_factory):
            self.assertFalse(menus.ImGuiSystemMenusMixin._is_single_player())
        self.assertEqual(seen, [pid for pid in range(12) for _ in (0, 1)])
        with self.assertRaises(ValueError):
            menus.Player(True)

    def test_reset_and_shutdown_clean_state_and_windows(self):
        self.h.set_system_menu_open(True)
        self.h._on_sys_action("sys:quit_war3")
        self.h.reset()
        self.assertFalse(self.h._sys_menu_open)
        self.assertFalse(self.h._game_paused_by_menu)
        self.assertIsNone(self.h._sys_confirm_action)
        self.h.shutdown()
        self.assertTrue(self.h._destroyed)
        self.assertNotIn(self.h.WIN_SYS_MENU, self.overlay.windows)
        self.assertNotIn(self.h.WIN_SYS_CONFIRM, self.overlay.windows)


if __name__ == "__main__":
    unittest.main()
