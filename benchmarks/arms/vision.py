"""Estimate two tabletop cube poses from a calibrated RGB-D camera."""

import cv2
import numpy as np


def scan(sim, side=768, name="agentview"):
    # Camera parameters and depth calibration only. No object IDs or segmentation.
    cam = sim.model.camera_name2id(name)
    rgb, depth = sim.render(camera_name=name, height=side, width=side, depth=True)
    rgb = rgb[::-1].astype(float)
    near = sim.model.vis.map.znear * sim.model.stat.extent
    far = sim.model.vis.map.zfar * sim.model.stat.extent
    z = near / (1 - depth[::-1].astype(float) * (1 - near / far))
    focal = 0.5 * side / np.tan(np.deg2rad(sim.model.cam_fovy[cam]) / 2)
    rot = sim.data.cam_xmat[cam].reshape(3, 3)
    pos = sim.data.cam_xpos[cam]
    r, g, b = rgb.transpose(2, 0, 1)

    def square(mask, edge):
        y, x = np.nonzero(mask)
        rays = np.column_stack(
            (
                (x + 0.5 - side / 2) / focal,
                (side / 2 - y - 0.5) / focal,
                -np.ones_like(x),
            )
        )
        pts = rays * z[y, x, None] @ rot.T + pos
        # Only the top face, at the known tabletop height plus cube size.
        face = pts[
            (abs(pts[:, 2] - (0.80 + edge)) < 0.002)
            & (abs(pts[:, :2]) < 0.13).all(axis=1)
        ]
        if len(face) < 30:
            raise ValueError("missing top face")
        center, sizes, angle = cv2.minAreaRect(face[:, :2].astype(np.float32))
        if not all(0.75 * edge < s < 1.2 * edge for s in sizes):
            raise ValueError("ambiguous top face")
        return np.array([*center, np.median(face[:, 2]) - edge / 2]), np.deg2rad(angle)

    def find(mask, edge):
        try:
            return square(mask, edge)
        except ValueError:
            return None, None

    source, orientation = find((r > 1.5 * g) & (r > 1.5 * b) & (r > 35), 0.04)
    target, _ = find((g > 1.35 * r) & (g > 1.35 * b) & (g > 30), 0.05)
    blue = (b > 1.65 * g) & (b > 1.65 * r) & (b > 65)
    return (
        rgb.astype(np.uint8),
        source,
        target,
        orientation,
        blue.sum() > side * side * 0.001,
    )


def observe(sim, side=768):
    _, source, target, angle, _ = scan(sim, side)
    if source is None or target is None:
        raise ValueError("missing or ambiguous top face")
    return source, target, angle
