import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from war3py_studio.ui_designer.schema import (  # noqa: E402
    WIDGET_TYPE_META,
    compile_layout_to_imgui_windows,
    normalize_layout_doc,
)
from war3py_studio.core import render_preset_library  # noqa: E402

LAYOUT_DIR = ROOT / "tools" / "templates" / "project_base" / "ui_layouts"
LAYOUTS = [
    LAYOUT_DIR / "09_sys_f9_quest.ui.json",
    LAYOUT_DIR / "10_sys_f10_menu.ui.json",
    LAYOUT_DIR / "11_sys_f12_log.ui.json",
]


def iter_actions(value):
    if isinstance(value, dict):
        if value.get("action"):
            yield str(value["action"])
        for child in value.values():
            yield from iter_actions(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_actions(child)


def iter_widgets(value):
    if isinstance(value, dict):
        if "type" in value and "id" in value:
            yield value
        for child in value.values():
            yield from iter_widgets(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_widgets(child)


class SystemMenuTemplateTests(unittest.TestCase):
    def load(self, path):
        with path.open(encoding="utf-8") as handle:
            return json.load(handle)

    def test_templates_are_valid_and_use_known_widgets(self):
        for path in LAYOUTS:
            with self.subTest(path=path.name):
                doc = self.load(path)
                self.assertEqual(doc["schema_version"], 1)
                self.assertEqual(doc["canvas"], {"width": 1920, "height": 1080})
                normalized = normalize_layout_doc(doc, default_id=path.stem)
                self.assertEqual(normalized["id"], doc["id"])
                self.assertTrue(normalized["widgets"])
                self.assertTrue(all(w["type"] in WIDGET_TYPE_META for w in normalized["widgets"]))
                compile_layout_to_imgui_windows(normalized)

    def test_f10_contract_and_render_card(self):
        doc = self.load(LAYOUTS[1])
        widgets = doc["widgets"]
        by_id = {w["id"]: w for w in widgets}
        self.assertEqual(by_id["f10_tabs"]["type"], "tabs")
        labels = [item["label"] for item in by_id["f10_tabs"]["props"]["items"]]
        self.assertEqual(labels, ["画面与镜头", "音频设置", "操作辅助", "操作说明"])
        self.assertIn("sys_card_camera", by_id)
        self.assertIn("sys_card_visuals", by_id)
        render = by_id["sys_card_render_v050"]
        self.assertEqual(render["name"], "现代渲染与特效 (v0.5.0)")
        actions = set(iter_actions(doc))
        required = {
            "sys:leave_match", "sys:quit_war3", "sys:resume",
            "sys:cfg_render_mode", "sys:cfg_lut_preset", "sys:cfg_ssao_on",
            "sys:cfg_bloom_intensity", "sys:cfg_cas_sharpness", "sys:cfg_vfx_tier",
        }
        self.assertTrue(required.issubset(actions))
        footer = by_id["f10_footer"]["props"]["buttons"]
        self.assertEqual({button["action"] for button in footer}, {
            "sys:open_f9", "sys:open_f12", "sys:leave_match", "sys:quit_war3", "sys:resume",
        })

    def test_no_development_path_leaks(self):
        forbidden = ("PY" + "\u9879\u76ee0001", "\u6697\u9ed1" + "\u5723\u57df\u9632\u7ebf", "D" + ":" + "\\\\\u9b54\u517d\u5185\u7f6e", "Aa" + "123123")
        for path in LAYOUTS:
            raw = path.read_text(encoding="utf-8")
            for token in forbidden:
                with self.subTest(path=path.name, token=token):
                    self.assertNotIn(token, raw)

    def test_schema_round_trip_includes_combo(self):
        doc = self.load(LAYOUTS[1])
        normalized = normalize_layout_doc(doc)
        combo = next(widget for widget in normalized["widgets"] if widget["type"] == "combo")
        self.assertEqual(combo["props"]["items"], doc["widgets"][next(i for i, w in enumerate(doc["widgets"]) if w["id"] == combo["id"])]["props"]["items"])
        compiled = compile_layout_to_imgui_windows(normalized)
        def contains_combo(value):
            if isinstance(value, dict):
                if value.get("type") == "combo":
                    return True
                return any(contains_combo(child) for child in value.values())
            if isinstance(value, list):
                return any(contains_combo(child) for child in value)
            return False
        self.assertTrue(any(contains_combo(window) for _, window in compiled))

    def test_hardware_tiers_are_five_clean_numbered_profiles(self):
        numbered = {
            name: profile for name, profile in render_preset_library.HARDWARE_TIERS.items()
            if name != "auto"
        }
        self.assertEqual(set(numbered), {
            "tier4_ultra", "tier3_high", "tier2_low_igpu", "tier1_sm2", "tier0_nogpu_safe",
        })
        self.assertEqual({profile["value"] for profile in numbered.values()}, {0, 1, 2, 3, 4})
        labels = [profile["label"] for profile in numbered.values()]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertTrue(all(label.strip() and "?" not in label for label in labels))
        self.assertEqual(
            {name: profile["vram_budget_mib"] for name, profile in numbered.items()},
            {"tier4_ultra": 80, "tier3_high": 48, "tier2_low_igpu": 24,
             "tier1_sm2": 8, "tier0_nogpu_safe": 0},
        )

    def test_diablo_default_and_optional_opengl_banner_are_safe(self):
        doc = self.load(LAYOUTS[1])
        widgets = list(iter_widgets(doc["widgets"]))
        diablo_presets = set(render_preset_library.DIABLO4_PRESET_NAMES)
        self.assertTrue(diablo_presets)
        for name in diablo_presets:
            with self.subTest(preset=name):
                preset = render_preset_library.get_preset(name)
                self.assertTrue(render_preset_library.validate_preset(preset)[0])
                self.assertEqual(preset["v060_config"]["agx_tonemap"], True)
                self.assertIn(preset["recommended_gpu_tier"], render_preset_library.HARDWARE_TIERS)

        # Any future OpenGL warning banner must remain informational and bounded.
        for widget in widgets:
            text = json.dumps(widget, ensure_ascii=False).lower()
            if "opengl" not in text and "fallback" not in text:
                continue
            with self.subTest(widget=widget.get("id")):
                self.assertEqual(widget.get("action_mode", "none"), "none")
                self.assertNotIn("action", widget)
                self.assertGreater(float(widget.get("w", 0)), 0.0)
                self.assertGreater(float(widget.get("h", 0)), 0.0)


if __name__ == "__main__":
    unittest.main()
