"""对齐魔兽争霸3 World Editor (WE) 的 3D 透视轨道相机。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Tuple

import numpy as np


@dataclass
class WECamera:
    """对齐魔兽争霸3 WE 的 3D 透视轨道相机。"""

    target_x: float = 0.0
    target_y: float = 0.0
    target_z: float = 0.0
    yaw_deg: float = 0.0        # 0° = 朝正北 (+Y)，+X 在右侧
    pitch_deg: float = 56.0     # WE 默认俯角 56° (对应 WE 面板 304°)
    distance: float = 1650.0    # WE 默认镜头距离 1650
    fov_y_deg: float = 55.4  # 70° horizontal at the Warcraft 4:3 reference aspect.

    def reset_to_we(self, cx: float, cy: float, cz: float = 0.0, distance: float = 1650.0) -> None:
        self.target_x = float(cx)
        self.target_y = float(cy)
        self.target_z = float(cz)
        self.yaw_deg = 0.0
        self.pitch_deg = 56.0
        self.distance = max(450.0, min(8500.0, float(distance)))

    def basis(self) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        """返回 (eye, forward, right, up) 四个 3D 向量（右手系，Z 向上）。"""
        yaw = math.radians(self.yaw_deg)
        pitch = math.radians(max(20.0, min(88.5, self.pitch_deg)))
        cp = math.cos(pitch)
        sp = math.sin(pitch)
        sy = math.sin(yaw)
        cy = math.cos(yaw)

        forward = np.array([sy * cp, cy * cp, -sp], dtype=np.float32)
        right = np.array([cy, -sy, 0.0], dtype=np.float32)
        up = np.cross(right, forward).astype(np.float32)
        up_norm = float(np.linalg.norm(up))
        if up_norm > 1e-6:
            up /= up_norm

        target = np.array([self.target_x, self.target_y, self.target_z], dtype=np.float32)
        eye = target - forward * float(self.distance)
        return eye, forward, right, up

    def pan_screen_delta(self, dx: float, dy: float, view_w: int, view_h: int) -> None:
        h = max(1, int(view_h))
        fov_rad = math.radians(self.fov_y_deg)
        world_per_px = (2.0 * self.distance * math.tan(fov_rad * 0.5)) / h
        yaw = math.radians(self.yaw_deg)
        cy = math.cos(yaw)
        sy = math.sin(yaw)
        pitch_scale = 1.0 / max(0.35, math.sin(math.radians(self.pitch_deg)))
        move_r = -dx * world_per_px
        move_f = dy * world_per_px * pitch_scale
        self.target_x += move_r * cy + move_f * sy
        self.target_y += move_r * (-sy) + move_f * cy

    def orbit_delta(self, dx: float, dy: float) -> None:
        self.yaw_deg = (self.yaw_deg + dx * 0.35) % 360.0
        self.pitch_deg = max(22.0, min(88.0, self.pitch_deg + dy * 0.28))

    def zoom_step(self, step: int) -> None:
        factor = 0.86 if step > 0 else 1.16
        self.distance = max(420.0, min(8500.0, self.distance * factor))
