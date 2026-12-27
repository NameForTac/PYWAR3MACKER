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
_MAX_PIXELS = 16 * 1024 * 1024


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
    if (
        isinstance(width, bool)
        or isinstance(height, bool)
        or not isinstance(width, int)
        or not isinstance(height, int)
        or not (1 <= width <= 8192 and 1 <= height <= 8192)
        or width * height > _MAX_PIXELS
        or not isinstance(rgba, (bytes, bytearray, memoryview))
    ):
        raise ValueError("RGBA buffer size does not match dimensions")
    try:
        rgba_bytes = bytes(rgba)
    except (TypeError, ValueError) as exc:
        raise ValueError("RGBA buffer size does not match dimensions") from exc
    if len(rgba_bytes) != width * height * 4:
        raise ValueError("RGBA buffer size does not match dimensions")
    out = bytearray(rgba_bytes)
    apply_bevel = width >= 4 and height >= 4
    for y in range(height):
        dist_y = y if y < (height - 1 - y) else (height - 1 - y)
        for x in range(width):
            i = (y * width + x) * 4
            gray = (54 * rgba_bytes[i] + 183 * rgba_bytes[i + 1] + 19 * rgba_bytes[i + 2] + 128) >> 8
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

    try:
        assets_dir = Path(assets_dir)
        dest_base = Path(output_dir) if output_dir is not None else assets_dir
    except (TypeError, ValueError):
        return []
    try:
        source_roots = [p for p in assets_dir.rglob("*") if p.is_dir() and p.name.lower() == "commandbuttons"]
    except (OSError, RuntimeError, ValueError):
        return []
    generated: list[Path] = []
    if not source_roots:
        return generated
    existing_by_dir: dict[Path, set[str]] = {}
    pairs = []
    for root in sorted(source_roots, key=lambda p: p.as_posix().lower()):
        rel_parent = root.relative_to(assets_dir).parent
        target_dir = dest_base / rel_parent / "CommandButtonsDisabled"
        if target_dir not in existing_by_dir:
            try:
                existing_by_dir[target_dir] = (
                    {p.stem.lower() for p in target_dir.iterdir()} if target_dir.is_dir() else set()
                )
            except OSError:
                existing_by_dir[target_dir] = set()
        try:
            entries = sorted(root.iterdir(), key=lambda p: p.as_posix().lower())
        except OSError:
            continue
        for src in entries:
            pairs.append((src, target_dir))
    for src, target_dir in pairs:
        if not src.is_file() or src.suffix.lower() not in _PILLOW_READABLE_EXTS:
            continue
        match = _ACTIVE_RE.match(src.stem)
        if not match:
            continue
        target = target_dir / ("DIS" + match.group(1).upper() + match.group(2) + ".png")
        existing = existing_by_dir[target_dir]
        if target.stem.lower() in existing:
            continue
        try:
            with Image.open(src) as image:
                if image.width <= 0 or image.height <= 0 or image.width * image.height > _MAX_PIXELS:
                    continue
                rgba_image = image.convert("RGBA")
                try:
                    converted = make_disbtn_rgba(rgba_image.tobytes(), *rgba_image.size)
                    result = Image.frombytes("RGBA", rgba_image.size, converted)
                    try:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        result.save(target, format="PNG")
                    finally:
                        result.close()
                finally:
                    rgba_image.close()
        except Exception:
            # A corrupt, truncated, unsupported, or oversized source must not
            # abort generation for the remaining icons.
            continue
        generated.append(target)
        existing.add(target.stem.lower())
    return generated


__all__ = [
    "derive_btn_from_disbtn",
    "derive_disbtn_from_btn",
    "make_disbtn_rgba",
    "ensure_missing_disbtn_icons",
]
