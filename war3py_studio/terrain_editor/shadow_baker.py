"""Bake south-first, one-byte-per-pathing-cell Warcraft III shadow maps."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from .store import PlacedDoodad, PlacedUnit, W3eMap


def _vertex_heights(w3e: W3eMap) -> np.ndarray:
    shape = (w3e.grid_h, w3e.grid_w)
    layers = np.asarray(w3e.cliff_and_layers, dtype=np.uint8).reshape(shape) & 0x0F
    z = (np.asarray(w3e.ground_heights, dtype=np.float32).reshape(shape) - 8192) * 0.25
    z += (layers.astype(np.float32) - 2) * 128
    flags = np.asarray(w3e.flags_and_texs, dtype=np.uint8).reshape(shape)
    ramp = (flags & 0x50) == 0x10  # Marked, dry vertices only.
    if ramp.any():
        # Match get_ramp_footprint: two adjacent L, L, L+1 rows in either
        # direction. Shared midpoints receive the half-level lift only once.
        middle = np.zeros(shape, dtype=bool)
        for levels, marked, lift in ((layers, ramp, middle), (layers.T, ramp.T, middle.T)):
            pair = marked[:-1] & marked[1:] & (levels[:-1] == levels[1:])
            valid = pair[:, :-2] & pair[:, 1:-1] & pair[:, 2:]
            a, b, c = levels[:-1, :-2], levels[:-1, 1:-1], levels[:-1, 2:]
            valid &= ((a == b) & (c == b + 1)) | ((c == b) & (a == b + 1))
            lift[:-1, 1:-1] |= valid
            lift[1:, 1:-1] |= valid
        z[middle] += 64
    return z


def _bilinear(z: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Sample a rectangular set of interior points in vertex coordinates."""
    ix, iy = x.astype(np.intp), y.astype(np.intp)
    fx = (x - ix).astype(np.float32)
    fy = (y - iy).astype(np.float32)[:, None]
    # Interpolate across the short vertex axis before expanding to full size.
    rows = np.ascontiguousarray(z[:, ix] * (1 - fx) + z[:, ix + 1] * fx)
    return rows[iy] * (1 - fy) + rows[iy + 1] * fy


def _terrain_shadows(z: np.ndarray, sx: float, sy: float, sz: float) -> np.ndarray:
    sh, sw = (z.shape[0] - 1) * 4, (z.shape[1] - 1) * 4
    mask = np.zeros((sh, sw), dtype=bool)
    horizontal = math.hypot(sx, sy)
    if horizontal == 0:
        return mask
    rise = 32.0 * sz / horizontal
    relief = float(np.ptp(z))
    if relief <= rise + 18.0:
        return mask

    x = (np.arange(sw, dtype=np.float32) + 0.5) * 0.25
    y = (np.arange(sh, dtype=np.float32) + 0.5) * 0.25
    here = _bilinear(z, x, y)
    for k in range(1, 25):
        threshold = rise * k + 18.0
        if threshold >= relief:
            break
        # Each 32-unit horizontal step samples the original bilinear surface.
        # Clip the receiving region so rays never wrap across a map boundary.
        tx = x + k * sx / (4 * horizontal)
        ty = y + k * sy / (4 * horizontal)
        x0, x1 = np.searchsorted(tx, (0, z.shape[1] - 1))
        y0, y1 = np.searchsorted(ty, (0, z.shape[0] - 1))
        if x0 >= x1 or y0 >= y1:
            break
        sample = _bilinear(z, tx[x0:x1], ty[y0:y1])
        mask[y0:y1, x0:x1] |= sample > here[y0:y1, x0:x1] + threshold
    return mask


def _stamp_capsules(mask: np.ndarray, w3e: W3eMap, casters: list, dx: float, dy: float) -> None:
    """Sweep each caster's elliptical footprint along a projected segment."""
    if not casters:
        return
    sh, sw = mask.shape
    x, y, rx, ry, length = np.asarray(casters, dtype=np.float64).T
    # Integer indices refer to pixel centers, 16 world units inside each cell.
    x = (x - w3e.center_x) / 32.0 - 0.5
    y = (y - w3e.center_y) / 32.0 - 0.5
    rx, ry = rx / 32.0, ry / 32.0
    vx, vy = length * (dx / 32.0), length * (dy / 32.0)
    left = np.maximum(0, np.ceil(np.minimum(x, x + vx) - rx))
    right = np.minimum(sw - 1, np.floor(np.maximum(x, x + vx) + rx))
    bottom = np.maximum(0, np.ceil(np.minimum(y, y + vy) - ry))
    top = np.minimum(sh - 1, np.floor(np.maximum(y, y + vy) + ry))
    visible = (left <= right) & (bottom <= top)
    if not visible.any():
        return

    # Batch similar bounding boxes so a large building cannot inflate the
    # temporary arrays used to rasterize thousands of small trees.
    widths, heights = right - left + 1, top - bottom + 1
    spans = np.maximum(widths, heights)
    order = np.flatnonzero(visible)
    order = order[np.argsort(spans[order])]
    end = len(order)
    while end:
        span = int(spans[order[end - 1]])
        start = max(0, end - max(1, 262144 // (span * span)))
        ids = order[start:end]
        end = start
        px = left[ids].astype(np.intp)[:, None] + np.arange(int(widths[ids].max()))
        py = bottom[ids].astype(np.intp)[:, None] + np.arange(int(heights[ids].max()))
        # In footprint coordinates the ellipse is a unit circle. Project each
        # pixel onto the closest point of the segment, including both caps.
        u = ((px - x[ids, None]) / rx[ids, None])[:, None, :]
        v = ((py - y[ids, None]) / ry[ids, None])[:, :, None]
        a = (vx[ids] / rx[ids])[:, None, None]
        b = (vy[ids] / ry[ids])[:, None, None]
        t = (u * a + v * b) / np.maximum(a * a + b * b, 1e-20)
        np.clip(t, 0, 1, out=t)
        hit = (u - t * a) ** 2 + (v - t * b) ** 2 <= 1.0
        hit &= (px <= right[ids, None])[:, None, :]
        hit &= (py <= top[ids, None])[:, :, None]
        obj, row, col = np.nonzero(hit)
        mask[py[obj, row], px[obj, col]] = True


def bake_war3_shadow_map(
    w3e: W3eMap,
    doodads: Sequence[PlacedDoodad],
    doodad_meta_map: Dict[str, Dict[str, str]],
    sun_dir: Tuple[float, float, float] = (-0.64, -0.50, 0.58),
    model_bounds_fn: Optional[Callable[[str, int], Optional[Tuple[float, float]]]] = None,
    units: Optional[Sequence[PlacedUnit]] = None,
    unit_meta_map: Optional[Dict[str, Dict[str, str]]] = None,
) -> bytes:
    """Bake terrain and approximate object silhouettes into raw war3map.shd bytes.

    sun_dir points toward the sun. Model bounds are unscaled (radius, height)
    in world units. Rows run south to north and columns west to east.
    """
    sx, sy, sz = map(float, sun_dir)
    norm = math.hypot(sx, sy, sz)
    if not math.isfinite(norm) or sz <= 0.1:
        raise ValueError("sun_dir must be finite with sz > 0.1")
    if not w3e.wpm_w or not w3e.wpm_h:
        return b""
    sx, sy, sz = sx / norm, sy / norm, sz / norm
    mask = _terrain_shadows(_vertex_heights(w3e), sx, sy, sz)
    horizontal = math.hypot(sx, sy)
    dx, dy = (-sx / horizontal, -sy / horizontal) if horizontal else (0.0, 0.0)
    projection = 0.65 / max(0.25, sz)

    casters = []
    for d in doodads:
        meta = doodad_meta_map.get(d.type_id, {})
        if str(meta.get("shadow", "1")).strip() == "0":
            continue
        bounds = model_bounds_fn(d.type_id, d.variation) if model_bounds_fn is not None else None
        if bounds is None:
            radius = float(meta.get("radius") or 42.0)
            height = radius * 2.2
        else:
            radius, height = bounds
        rx = max(24.0, radius * min(4.0, max(0.2, d.scale_x)) * 0.72)
        ry = max(24.0, radius * min(4.0, max(0.2, d.scale_y)) * 0.72)
        length = min(480.0, height * min(4.0, max(0.2, d.scale_z)) * projection)
        casters.append((d.x, d.y, rx, ry, length))

    if units is not None and unit_meta_map is not None:
        for unit in units:
            meta = unit_meta_map.get(unit.type_id, {})
            if str(meta.get("is_bldg", "")).strip() != "1" and not (meta.get("building_shadow") or "").strip():
                continue
            collision = float(meta.get("collision") or 64.0)
            rx = max(24.0, float(meta.get("shadow_w") or 2 * collision) * 0.5)
            ry = max(24.0, float(meta.get("shadow_h") or 2 * collision) * 0.5)
            casters.append((unit.x, unit.y, rx, ry, min(480.0, max(rx, ry) * projection)))

    _stamp_capsules(mask, w3e, casters, dx, dy)
    return np.where(mask, np.uint8(0xFF), np.uint8(0x00)).tobytes()


def save_shd(shd_path: Path, shd_bytes: bytes) -> None:
    """Write the raw shadow map without a header."""
    shd_path.parent.mkdir(parents=True, exist_ok=True)
    shd_path.write_bytes(shd_bytes)
