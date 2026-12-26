# -*- coding: utf-8 -*-
"""
ui/u17_ui_assets.py — 通用 9-slice UI 皮肤与分类图标贴图解析中心（零业务耦合）

支持：
- `ui_skin_v2/*.png`：9-slice 通用窗口/面板/卡片/按钮/横幅/槽位/进度槽皮肤；
- `ui_icons/<category>/<key>.png`：任意分类图标与卡图通用解析（并提供常用别名）。
"""
from __future__ import annotations

import math
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_PATH_CACHE: Dict[Tuple[str, str, str], str] = {}
_PRELOAD_CACHE: Dict[str, List[str]] = {}
_ROOT_CACHE: Dict[str, Path] = {}
_CACHE_LOCK = threading.RLock()


def _assets_root() -> Path:
    env_dir = os.environ.get("WAR3PY_ASSETS_DIR", "").strip()
    with _CACHE_LOCK:
        cached = _ROOT_CACHE.get(env_dir)
        if cached is not None:
            return cached
        root = Path(env_dir) if env_dir else Path(__file__).resolve().parent.parent / "assets"
        _ROOT_CACHE[env_dir] = root
        return root


def _resolve_asset(subdir: str, filename: str) -> str:
    if not filename:
        return ""
    root = _assets_root()
    key = (str(root), str(subdir), str(filename))
    with _CACHE_LOCK:
        cached = _PATH_CACHE.get(key)
        if cached is not None:
            return cached
    p = root / str(subdir) / str(filename)
    try:
        val = str(p) if p.is_file() else ""
    except (OSError, ValueError):
        val = ""
    with _CACHE_LOCK:
        _PATH_CACHE[key] = val
    return val


def clear_asset_cache() -> None:
    with _CACHE_LOCK:
        _PATH_CACHE.clear()
        _PRELOAD_CACHE.clear()
        _ROOT_CACHE.clear()


# 9-slice 默认切分表：(filename, bg_slice_uv[4], bg_slice_px[4])
_SKIN_SPECS: Dict[str, Tuple[str, List[float], List[float]]] = {
    "modal": ("modal_frame.png", [0.092, 0.195, 0.092, 0.195], [44.0, 44.0, 44.0, 44.0]),
    "top_hud": ("top_hud_bar.png", [0.05, 0.18, 0.05, 0.18], [20.0, 12.0, 20.0, 12.0]),
    "boss_bar": ("boss_bar.png", [0.05, 0.18, 0.05, 0.18], [20.0, 12.0, 20.0, 12.0]),
    "hud_panel": ("hud_panel.png", [0.10, 0.10, 0.10, 0.10], [14.0, 14.0, 14.0, 14.0]),
    "card_normal": ("card_normal.png", [0.06, 0.06, 0.06, 0.06], [10.0, 10.0, 10.0, 10.0]),
    "card_selected": ("card_selected.png", [0.07, 0.07, 0.07, 0.07], [12.0, 12.0, 12.0, 12.0]),
    "header_banner": ("header_banner.png", [0.04, 0.16, 0.04, 0.16], [12.0, 6.0, 12.0, 6.0]),
    "progress_track": ("progress_track.png", [0.02, 0.10, 0.02, 0.10], [3.0, 3.0, 3.0, 3.0]),
    "resource_slot": ("resource_slot.png", [0.04, 0.18, 0.04, 0.18], [10.0, 6.0, 10.0, 6.0]),
    "slot_normal": ("slot_normal.png", [0.10, 0.10, 0.10, 0.10], [10.0, 10.0, 10.0, 10.0]),
    "slot_legend": ("slot_legend.png", [0.12, 0.12, 0.12, 0.12], [12.0, 12.0, 12.0, 12.0]),
    "btn_primary": ("btn_primary.png", [0.06, 0.18, 0.06, 0.18], [12.0, 8.0, 12.0, 8.0]),
    "btn_secondary": ("btn_secondary.png", [0.06, 0.18, 0.06, 0.18], [12.0, 8.0, 12.0, 8.0]),
    "btn_danger": ("btn_danger.png", [0.06, 0.18, 0.06, 0.18], [12.0, 8.0, 12.0, 8.0]),
    "btn_tab_active": ("btn_tab_active.png", [0.06, 0.18, 0.06, 0.18], [12.0, 8.0, 12.0, 8.0]),
}


def skin_path(kind: str) -> str:
    spec = _SKIN_SPECS.get(kind)
    if spec is None:
        fname = kind if kind.endswith(".png") else f"{kind}.png"
        return _resolve_asset("ui_skin_v2", fname)
    return _resolve_asset("ui_skin_v2", spec[0])


def skin_props(kind: str) -> Dict[str, Any]:
    """返回可直接解包进 Window / HeaderBanner / Progress / ImageSlot / Card 的 9-slice 贴图字段。"""
    spec = _SKIN_SPECS.get(kind)
    if spec is None:
        return {}
    path = _resolve_asset("ui_skin_v2", spec[0])
    if not path:
        return {}
    return {
        "bg_texture": path,
        "bg_slice": list(spec[1]),
        "bg_slice_px": list(spec[2]),
    }


def btn_skin_props(style: str = "secondary") -> Dict[str, Any]:
    key = style if style.startswith("btn_") else f"btn_{style}"
    if key not in _SKIN_SPECS:
        key = "btn_secondary"
    return skin_props(key)


def card_btn_skin_props(style: str = "secondary") -> Dict[str, Any]:
    raw = btn_skin_props(style)
    if not raw:
        return {}
    return {
        "btn_bg_texture": raw["bg_texture"],
        "btn_bg_slice": raw["bg_slice"],
        "btn_bg_slice_px": raw["bg_slice_px"],
    }


_BAR_FILL_FILES: Dict[str, str] = {
    "hp": "bar_fill_hp.png",
    "warn": "bar_fill_warn.png",
    "danger": "bar_fill_danger.png",
    "mp": "bar_fill_mp.png",
    "xp": "bar_fill_xp.png",
    "shield": "bar_fill_shield.png",
}


def bar_fill_path(kind: str = "hp") -> str:
    """返回血条/蓝条/经验条/护盾质感填充贴图路径（`ui_skin_v2/bar_fill_*.png`）。"""
    fname = _BAR_FILL_FILES.get(str(kind or "hp").lower(), "bar_fill_hp.png")
    return _resolve_asset("ui_skin_v2", fname)


def hp_fill_kind(ratio: float) -> str:
    """按生命比例返回对应健康态填充贴图种类：hp(>50%) / warn(>25%) / danger(<=25%)。"""
    try:
        ratio_f = float(ratio)
    except (TypeError, ValueError):
        ratio_f = 0.0
    if not math.isfinite(ratio_f):
        ratio_f = 0.0
    if ratio_f > 0.5:
        return "hp"
    if ratio_f > 0.25:
        return "warn"
    return "danger"


def bar_skin_props(fill_kind: str = "hp", *, track: bool = True) -> Dict[str, Any]:
    """返回可直接解包进 `progress` 控件的槽位底图 + 填充贴图字典。"""
    out: Dict[str, Any] = skin_props("progress_track") if track else {}
    fp = bar_fill_path(fill_kind)
    if fp:
        out["fill_texture"] = fp
    return out


def world_bar_tex(name: str) -> str:
    """返回 3D 头顶血条专用框体/徽章贴图路径（`ui_skin_v2/<name>.png`）。"""
    if not name:
        return ""
    fname = name if name.endswith(".png") else f"{name}.png"
    return _resolve_asset("ui_skin_v2", fname)


_SKILL_FRAME_FILES: Dict[str, str] = {
    "command": "frame_skill_command.png",
    "passive": "frame_skill_passive.png",
    "innate": "frame_skill_innate.png",
    "active": "frame_skill_active.png",
    "toggle": "frame_skill_toggle.png",
    "ultimate": "frame_skill_ultimate.png",
}


def skill_frame_path(tier: str = "active") -> str:
    """返回技能主/被动 6 档透明镂空覆盖框贴图路径（`ui_skin_v2/frame_skill_<tier>.png`）。"""
    key = str(tier or "active").strip().lower()
    fname = _SKILL_FRAME_FILES.get(key, _SKILL_FRAME_FILES["active"])
    return _resolve_asset("ui_skin_v2", fname)


def skill_frame_props(tier: str = "active") -> Dict[str, Any]:
    """返回可直接解包进 `icon_slot` 的分级覆盖框字段（`frame_texture`）。"""
    fp = skill_frame_path(tier)
    return {"frame_texture": fp} if fp else {}


def icon_path(category: str, key: str) -> str:
    """通用图标解析入口：解析 `ui_icons/<category>/<key>.png`。"""
    if not category or not key:
        return ""
    fname = key if key.endswith(".png") else f"{key}.png"
    return _resolve_asset(f"ui_icons/{category}", fname)


def hero_portrait(hero_id: str) -> str:
    return icon_path("heroes", hero_id)


def badge_icon(badge_id: str) -> str:
    return icon_path("badges", badge_id)


def portal_banner(portal_id: str) -> str:
    return icon_path("portals", portal_id)


_HB_HERO_PREFIX_MAP: Dict[str, str] = {
    "h01": "h01_paladin",
    "h02": "h02_archmage",
    "h03": "h03_blademaster",
    "h04": "h04_frostlord",
    "h05": "h05_alchemist",
    "h06": "h06_forgemaster",
    "h07": "h07_demonhunter",
    "h08": "h08_necromancer",
    "h09": "h09_windranger",
    "h10": "h10_earthshaker",
    "h11": "h11_shadowassassin",
    "h12": "h12_pyromancer",
    "h13": "h13_starwarden",
    "h14": "h14_tinker",
    "h15": "h15_pitlord",
}


def talent_icon(talent_id: str) -> str:
    tid = str(talent_id or "").strip()
    if not tid:
        return ""
    direct = icon_path("talents", tid)
    if direct:
        return direct
    if tid.startswith("hb_"):
        parts = tid.split("_")
        if len(parts) >= 2:
            hero_key = _HB_HERO_PREFIX_MAP.get(parts[1], "")
            if hero_key:
                hp = hero_portrait(hero_key)
                if hp:
                    return hp
    return icon_path("talents", "evo_multishot")


def item_icon(item_key: str) -> str:
    return icon_path("items", item_key)


_ITEM_EXACT_ICONS: Dict[str, str] = {
    "q01_warden_badge": "relic_badge",
    "q01_warden_spear": "relic_spear",
    "q02_fountain_dew": "relic_chalice",
    "q02_pure_ring": "relic_ring",
    "q03_dwarf_blueprint": "relic_tome",
    "q03_forge_gauntlets": "relic_gauntlet",
    "q04_astral_codex": "relic_tome",
    "q04_astral_quill": "relic_staff_atiesh",
    "q05_light_crown": "relic_crown",
    "q05_light_plate": "relic_aegis",
    "q05_dark_ring": "relic_ring",
    "q05_dark_cloak": "relic_cloak",
    "q06_first_robe": "relic_cloak",
    "q06_seven_sages_ring": "relic_ring",
    "q07_master_pan": "relic_gauntlet",
    "q07_lucky_horseshoe": "relic_badge",
    "q08_ashbringer": "relic_blade_holy",
    "q08_corrupted_ashbringer": "relic_blade_dark",
    "q08_silver_hand_sigil": "relic_badge",
    "q09_element_core": "relic_crystal",
    "q09_prismatic_ring": "relic_ring",
    "q10_last_stand_shield": "relic_aegis",
    "q10_sanctuary_banner": "relic_badge",
    "q13_ghost_lantern": "relic_lantern",
    "q22_ward_bell": "relic_bell",
    "relic_reverse_watch": "relic_hourglass",
    "mythic_infinity_hourglass": "relic_hourglass",
    "mid_astral_refresher": "relic_hourglass",
    "artifact_atiesh_7star": "relic_staff_atiesh",
}

_ITEM_KEYWORD_ICONS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("沙漏", "怀表", "时", "hourglass", "watch", "chrono", "time"), "relic_hourglass"),
    (("埃提耶什", "法杖", "魔杖", "atiesh", "staff", "wand"), "relic_staff_atiesh"),
    (("堕落", "深渊", "腐化", "暗影", "鲜血", "弑神", "corrupt", "void", "dark", "blood"), "relic_blade_dark"),
    (("灰烬", "圣剑", "圣光", "破晓", "烈焰", "ashbringer", "holy", "flame", "dawn"), "relic_blade_holy"),
    (("长矛", "枪", "戟", "spear", "lance", "halberd"), "relic_spear"),
    (("法典", "书", "卷", "蓝图", "羽笔", "codex", "tome", "scroll", "book"), "relic_tome"),
    (("王冠", "冠", "头盔", "兜帽", "crown", "helm", "hood"), "relic_crown"),
    (("披风", "斗篷", "战袍", "长袍", "cloak", "robe", "mantle"), "relic_cloak"),
    (("盾", "壁垒", "庇护", "胸甲", "战甲", "aegis", "shield", "plate", "bastion"), "relic_aegis"),
    (("护手", "拳套", "铁锤", "熔炉", "gauntlet", "forge", "hammer", "glove"), "relic_gauntlet"),
    (("魔核", "晶核", "水晶", "元素", "棱镜", "core", "crystal", "element", "prism"), "relic_crystal"),
    (("圣杯", "露", "泉", "酒", "药", "chalice", "dew", "fountain", "potion", "brew"), "relic_chalice"),
    (("幽灵", "提灯", "船", "灯", "魂", "lantern", "ghost", "ship", "soul"), "relic_lantern"),
    (("钟", "铃", "号角", "bell", "horn", "chime"), "relic_bell"),
    (("戒", "指环", "印戒", "ring", "band", "signet"), "relic_ring"),
    (("徽章", "徽记", "战旗", "勋章", "护符", "badge", "sigil", "banner", "crest"), "relic_badge"),
)


def resolve_equipment_icon(
    item_id: str = "",
    *,
    name: str = "",
    equip_slot: str = "",
    rarity: int = 1,
    extra: Optional[Dict[str, Any]] = None,
) -> str:
    """为任意装备/支线神器/合成树/神话/守城圣物解析 guaranteed 非空暗黑风 PNG 图标。"""
    iid = str(item_id or "").strip()
    ex = extra or {}
    # 1. 精确 item_id / quest_item_id / recipe_id 匹配
    for cand in (iid, str(ex.get("quest_item_id", "")), str(ex.get("recipe_id", ""))):
        if not cand:
            continue
        direct = item_icon(cand)
        if direct:
            return direct
        mapped = _ITEM_EXACT_ICONS.get(cand)
        if mapped:
            p = item_icon(mapped)
            if p:
                return p
    # 2. 共鸣魔核优先给元素水晶核图标
    if float(ex.get("resonance_bonus", 0.0) or 0.0) > 0.0:
        p = item_icon("relic_crystal") or item_icon("core_basic")
        if p:
            return p
    # 3. 名称与 ID 语义关键词匹配
    hay = f"{iid.lower()} {str(name or '').lower()}"
    for kws, key in _ITEM_KEYWORD_ICONS:
        if any(kw in hay for kw in kws):
            p = item_icon(key)
            if p:
                return p
    # 4. 槽位 + 阶位兜底（永不返回空串）
    es = str(equip_slot or "").lower()
    try:
        rarity_f = float(rarity or 1)
    except (TypeError, ValueError):
        rarity_f = 1.0
    r = max(1, min(5, int(rarity_f))) if math.isfinite(rarity_f) else 1
    if "armor" in es:
        return item_icon(f"arm_t{min(3, r)}") or item_icon("relic_aegis")
    if "acc" in es:
        return item_icon("relic_ring" if r >= 4 else "core_basic") or item_icon("relic_badge")
    return item_icon(f"wpn_t{r}") or item_icon("wpn_t3")


def exclusive_weapon_icon(hero_id: str) -> str:
    return icon_path("items", f"excl_{hero_id}")


def skill_icon(skill_id: str) -> str:
    return icon_path("skills", skill_id)


def hud_icon(icon_key: str) -> str:
    """返回 HUD 资源/属性透明底图标路径（`ui_icons/hud/<key>.png`）。"""
    return icon_path("hud", icon_key)


def collect_preload_textures() -> List[str]:
    """收集启动时应预热解码的极简暗黑 UI 皮肤与核心徽章/头像列表。"""
    root = _assets_root()
    cache_key = str(root)
    with _CACHE_LOCK:
        cached = _PRELOAD_CACHE.get(cache_key)
        if cached is not None:
            return list(cached)
    out: List[str] = []
    try:
        for sub in ("ui_skin_v2", "ui_icons/hud", "ui_icons/badges", "ui_icons/heroes"):
            d = root / sub
            if d.is_dir():
                out.extend(str(fp) for fp in sorted(d.glob("*.png")))
    except (OSError, ValueError):
        out = []
    with _CACHE_LOCK:
        _PRELOAD_CACHE[cache_key] = out
    return list(out)


__all__ = [
    "badge_icon",
    "bar_fill_path",
    "bar_skin_props",
    "btn_skin_props",
    "card_btn_skin_props",
    "clear_asset_cache",
    "collect_preload_textures",
    "exclusive_weapon_icon",
    "hero_portrait",
    "hp_fill_kind",
    "hud_icon",
    "item_icon",
    "portal_banner",
    "resolve_equipment_icon",
    "skill_frame_path",
    "skill_frame_props",
    "skill_icon",
    "skin_path",
    "skin_props",
    "talent_icon",
    "world_bar_tex",
]
