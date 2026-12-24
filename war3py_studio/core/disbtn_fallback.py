"""Pure-Python fallback generation for missing Warcraft III disabled icons (exact C mmr_asset_loader parity)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional


# Ordered longest-prefix-first so DISPASBTN/DISATCBTN match before DISPAS/DISATC/DISBTN.
_DISABLED_RE = re.compile(r"^DIS(PASBTN|ATCBTN|BTN|PAS|ATC)(.+)$", re.IGNORECASE)
_ACTIVE_RE = re.compile(r"^(PASBTN|ATCBTN|BTN|PAS|ATC)(.+)$", re.IGNORECASE)
_EXTS = {".png", ".webp", ".dds", ".tga", ".blp"}
_PILLOW_READABLE_EXTS = {".png", ".webp", ".tga"}


def _replace_icon_path(path: str, disabled: bool) -> Optional[str]:
    if not isinstance(path, str) or not path:
        return None
    text = path.replace("\\", "/")
    parent, _sep, filename = text.rpartition("/")
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    ext_text = ("." + filename.rsplit(".", 1)[1]) if "." in filename else ""
    if ext_text.lower() not in _EXTS:
        return None
    if disabled:
        match = _DISABLED_RE.match(stem)
        if not match:
            return None
        prefix = match.group(1).upper()
        tail = match.group(2)
        if parent.lower().endswith("/commandbuttonsdisabled") or parent.lower() == "commandbuttonsdisabled":
            new_parent = parent[: -len("CommandButtonsDisabled")] + "CommandButtons"
        else:
            new_parent = parent
        new_stem = prefix + tail
    else:
        match = _ACTIVE_RE.match(stem)
        if not match:
            return None
        prefix = match.group(1).upper()
        tail = match.group(2)
        if parent.lower().endswith("/commandbuttons") or parent.lower() == "commandbuttons":
            new_parent = parent[: -len("CommandButtons")] + "CommandButtonsDisabled"
        else:
            new_parent = parent
        new_stem = "DIS" + prefix + tail
    result = (new_parent + "/" if new_parent else "") + new_stem + ext_text
    return result.replace("/", "\\") if "\\" in path else result


def derive_btn_from_disbtn(path: str) -> Optional[str]:
    return _replace_icon_path(path, True)


def derive_disbtn_from_btn(path: str) -> Optional[str]:
    return _replace_icon_path(path, False)


def make_disbtn_rgba(rgba: bytes, width: int, height: int) -> bytes:
    """Deterministic integer fixed-point BT.709 grayscale + 0.55x darken + 2px bevel (matches C mmr_asset_make_disbtn_rgba)."""
    if width < 0 or height < 0 or len(rgba) != width * height * 4:
        raise ValueError("RGBA buffer size does not match dimensions")
    out = bytearray(rgba)
    apply_bevel = width >= 4 and height >= 4
    for y in range(height):
        dist_y = y if y < (height - 1 - y) else (height - 1 - y)
        for x in range(width):
            i = (y * width + x) * 4
            gray = (54 * rgba[i] + 183 * rgba[i + 1] + 19 * rgba[i + 2] + 128) >> 8
            value = (gray * 141 + 128) >> 8
            if apply_bevel:
                dist_x = x if x < (width - 1 - x) else (width - 1 - x)
                edge = dist_x if dist_x < dist_y else dist_y
                if edge == 0:
                    value = (value * 96 + 128) >> 8
                elif edge == 1:
                    value = (value * 168 + 128) >> 8
            if value > 255:
                value = 255
            out[i] = out[i + 1] = out[i + 2] = value
    return bytes(out)


def ensure_missing_disbtn_icons(assets_dir: Path, output_dir: Optional[Path] = None) -> list[Path]:
    from PIL import Image

    assets_dir = Path(assets_dir)
    source_root = assets_dir / "CommandButtons"
    destination_root = Path(output_dir) if output_dir is not None else assets_dir
    destination_root = destination_root / "CommandButtonsDisabled"
    generated: list[Path] = []
    if not source_root.is_dir():
        return generated
    existing = {p.name.lower() for p in destination_root.iterdir()} if destination_root.is_dir() else set()
    for src in sorted(source_root.iterdir(), key=lambda p: p.name.lower()):
        if not src.is_file() or src.suffix.lower() not in _PILLOW_READABLE_EXTS:
            continue
        match = _ACTIVE_RE.match(src.stem)
        if not match:
            continue
        target = destination_root / ("DIS" + match.group(1).upper() + match.group(2) + ".png")
        if target.name.lower() in existing:
            continue
        with Image.open(src) as image:
            rgba_image = image.convert("RGBA")
            converted = make_disbtn_rgba(rgba_image.tobytes(), *rgba_image.size)
            result = Image.frombytes("RGBA", rgba_image.size, converted)
            target.parent.mkdir(parents=True, exist_ok=True)
            result.save(target, format="PNG")
        generated.append(target)
        existing.add(target.name.lower())
    return generated


__all__ = [
    "derive_btn_from_disbtn",
    "derive_disbtn_from_btn",
    "make_disbtn_rgba",
    "ensure_missing_disbtn_icons",
]
