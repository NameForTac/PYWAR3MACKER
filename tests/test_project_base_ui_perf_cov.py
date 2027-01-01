from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PROJECT_BASE = ROOT / "tools" / "templates" / "project_base"
if str(PROJECT_BASE) not in sys.path:
    sys.path.insert(0, str(PROJECT_BASE))

from ui import u16_world_overlay as u16  # noqa: E402
from ui import u17_ui_assets as u17  # noqa: E402
from ui import u18_layout_binding as u18  # noqa: E402
from utils.modern_fx_client import ModernFxClient  # noqa: E402


class _Bridge:
    def __init__(self) -> None:
        self.calls = []
        self.handlers = []

    def on_action(self, prefix, callback):
        self.handlers.append((prefix, callback))

    def upsert_world_pin(self, *args, **kwargs):
        self.calls.append(("upsert", args, kwargs))

    def remove_world_pin(self, pin_id):
        self.calls.append(("remove", pin_id))

    def spawn_floating_text(self, *args, **kwargs):
        self.calls.append(("float", args, kwargs))
        return True

    def set_world_pin_style(self, **kwargs):
        self.calls.append(("pin_style", kwargs))

    def set_floating_text_style(self, **kwargs):
        self.calls.append(("float_style", kwargs))

    def set_world_bar_style(self, **kwargs):
        self.calls.append(("bar_style", kwargs))

    def clear_world_pins(self):
        self.calls.append(("clear_pins",))

    def clear_floating_texts(self):
        self.calls.append(("clear_float",))


class _MemoryFile:
    def __init__(self, path: str, text: str, mtime: int = 1) -> None:
        self.path = path
        self.name = Path(path).name
        self.text = text
        self.mtime = mtime

    def __fspath__(self):
        return self.path

    def __lt__(self, other):
        return self.path < other.path

    def is_file(self):
        return True

    def stat(self):
        return type("Stat", (), {"st_mtime_ns": self.mtime})()

    def read_text(self, encoding="utf-8"):
        return self.text


class _MemoryDir:
    def __init__(self, files) -> None:
        self.files = files

    def is_dir(self):
        return True

    def glob(self, pattern):
        return list(self.files)


class _AssetPath:
    def __init__(self, value: str) -> None:
        self.value = value

    def __truediv__(self, other):
        return _AssetPath(f"{self.value}/{other}")

    def __str__(self):
        return self.value

    def __lt__(self, other):
        return self.value < other.value

    @property
    def name(self):
        return self.value.rsplit("/", 1)[-1]

    def is_file(self):
        return self.name in {"modal_frame.png", "clock.png", "new.png"}

    def is_dir(self):
        return True

    def glob(self, pattern):
        if self.value.endswith("ui_skin_v2"):
            return [_AssetPath(self.value + "/modal_frame.png"), _AssetPath(self.value + "/new.png")]
        if self.value.endswith("ui_icons/hud"):
            return [_AssetPath(self.value + "/clock.png")]
        return []


class AssetCacheTests(unittest.TestCase):
    def test_paths_and_preload_cache_invalidate(self):
        root = _AssetPath("memory-assets")
        with patch.object(u17, "_assets_root", return_value=root):
            u17.clear_asset_cache()
            self.assertTrue(u17.skin_path("modal").endswith("modal_frame.png"))
            first = u17.collect_preload_textures()
            self.assertEqual(len(first), 3)
            first.clear()
            self.assertEqual(len(u17.collect_preload_textures()), 3)
            u17.clear_asset_cache()
            self.assertEqual(len(u17.collect_preload_textures()), 3)

    def test_public_helpers_handle_bad_values_and_missing_assets(self):
        self.assertEqual(u17.skin_path("missing"), "")
        self.assertEqual(u17.icon_path("", ""), "")
        self.assertEqual(u17.hp_fill_kind(float("nan")), "danger")
        self.assertEqual(u17.hp_fill_kind("bad"), "danger")
        self.assertIn(u17.resolve_equipment_icon(rarity=float("nan")), ("",))
        self.assertEqual(u17._HB_HERO_PREFIX_MAP, {})
        self.assertEqual(u17._ITEM_EXACT_ICONS, {})
        u17.register_hero_prefix_map({"u01": "unit_sample"})
        u17.register_item_exact_icons({"item_demo": "icon_demo"})
        try:
            self.assertEqual(u17._HB_HERO_PREFIX_MAP.get("u01"), "unit_sample")
            self.assertEqual(u17._ITEM_EXACT_ICONS.get("item_demo"), "icon_demo")
        finally:
            u17._HB_HERO_PREFIX_MAP.pop("u01", None)
            u17._ITEM_EXACT_ICONS.pop("item_demo", None)


class WorldOverlayTests(unittest.TestCase):
    def test_dirty_skip_actions_and_reset(self):
        bridge = _Bridge()
        with patch.object(u16, "imgui_overlay", bridge):
            overlay = u16.WorldOverlay()
            pin = overlay.pin_at(float("nan"), 2, 3, "hello")
            self.assertEqual((pin.x, pin.y, pin.z), (0.0, 2.0, 3.0))
            before = len(bridge.calls)
            pin.move(0.1, 2.1, 3.1)
            self.assertEqual(len(bridge.calls), before)
            self.assertGreaterEqual(overlay.dirty_skip_count, 1)
            pin.update(text="hello")
            self.assertGreaterEqual(overlay.dirty_skip_count, 2)
            self.assertTrue(overlay.float_text(float("nan"), 0, 0, "x"))
            overlay._on_pin_action(None)
            overlay._on_pin_action("wpin:bad")
            overlay.clear_all()
            overlay.reset()
            self.assertEqual(overlay.pin_count, 0)
            self.assertEqual(overlay.push_count, 0)

    def test_missing_bridge_and_invalid_unit_are_safe(self):
        with patch.object(u16, "imgui_overlay", None):
            overlay = u16.WorldOverlay()
            self.assertIsNotNone(overlay.pin_at(1, 2, 3, "x"))
            self.assertFalse(overlay.float_text(1, 2, 3, "x"))
            self.assertIsNone(overlay.pin_on_unit(None, "x"))
            overlay.set_pin_style(color="x")
            overlay.clear_all()

    def test_tier0_safe_passthrough_keeps_overlay_and_layout_safe(self):
        client = ModernFxClient(offline=True)
        self.assertEqual(client.get_takeover_mode(), 0)
        self.assertEqual(client.get_stats()["fallback_mode"], 0)

        bridge = _Bridge()
        with patch.object(u16, "imgui_overlay", bridge):
            overlay = u16.WorldOverlay()
            self.assertIsNotNone(overlay.pin_at(10, 20, 30, "safe"))
            self.assertEqual(overlay.pin_count, 1)

        registry = u18.UILayoutBindingRegistry()
        registry.get_binding = lambda _key: SimpleNamespace(
            rect=(0.0, 0.0, 100.0, 100.0), visible=True, anchor="top_left",
            props={}, children_by_id={}, child_local_rects={}, layout_id="tier0"
        )
        spec = {"x": 1, "y": 2, "w": 3, "h": 4, "layout_key": "missing"}
        result = registry.apply_to_window("tier0", spec)
        self.assertGreaterEqual(result["x"], 0.0)
        self.assertGreaterEqual(result["y"], 0.0)
        self.assertGreaterEqual(result["w"], 8.0)
        self.assertGreaterEqual(result["h"], 8.0)


class LayoutBindingTests(unittest.TestCase):
    def test_malformed_files_cycles_and_cache_reset(self):
        cycle = {
            "id": "cycle", "canvas": {"width": "NaN", "height": -1},
            "widgets": [
                {"id": "p", "type": "panel", "parent": "q", "x": -4, "y": -5, "w": -2, "h": None},
                {"id": "q", "type": "panel", "parent": "p", "x": 1, "y": 2, "w": 20, "h": 20},
                {"id": "text", "type": "text", "parent": "p", "x": 0, "y": 0, "w": 10, "h": 10},
            ],
        }
        reg = u18.UILayoutBindingRegistry()
        reg._dir = _MemoryDir([
            _MemoryFile("cycle.ui.json", json.dumps(cycle)),
            _MemoryFile("broken.ui.json", "{broken"),
        ])
        self.assertGreaterEqual(reg.reload(notify=False), 1)
        spec = {"layout_key": "p", "widgets": [{"id": "text", "type": "text"}]}
        first = reg.apply_to_window("win", spec)
        second = reg.apply_to_window("win", spec)
        self.assertIs(first, second)
        self.assertEqual(reg.cache_hits, 1)
        self.assertGreaterEqual(first["w"], 8.0)
        self.assertGreaterEqual(first["h"], 8.0)
        self.assertGreaterEqual(first["x"], 0.0)
        self.assertGreaterEqual(first["y"], 0.0)
        reg.reset()
        self.assertEqual(reg.cache_size, 0)
        self.assertEqual(reg.cache_hits, 0)
        self.assertEqual(reg.apply_to_window("win", None), {})

    def test_live_override_hot_reload_and_perf_budget(self):
        main = {"id": "main", "widgets": [{"id": "panel", "type": "panel", "x": 10, "y": 10, "w": 300, "h": 200}]}
        reg = u18.UILayoutBindingRegistry()
        reg._dir = _MemoryDir([_MemoryFile("main.ui.json", json.dumps(main))])
        reg.reload(notify=False)
        spec = {"layout_key": "panel", "widgets": []}
        start = time.perf_counter()
        for _ in range(10000):
            reg.apply_to_window("window", spec)
        elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 2.5)
        self.assertGreaterEqual(reg.cache_hits, 9999)
        self.assertEqual(reg.apply_live_doc({"id": "live", "widgets": [{"id": "panel", "type": "panel", "x": 20, "y": 20, "w": 320, "h": 220}]}), ["panel"])
        self.assertTrue(reg.clear_live_overrides())
        self.assertTrue(reg.poll_hot_reload(0.0) in (False, True))


if __name__ == "__main__":
    unittest.main()
