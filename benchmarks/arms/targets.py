"""Single-frame RGB-D localization. Never read object state or instance IDs."""

import cv2
import numpy as np


def clouds(sim, side=768, camera="birdview"):
    k = sim.model.camera_name2id(camera)
    rgb, depth = sim.render(camera_name=camera, width=side, height=side, depth=True)
    near = sim.model.vis.map.znear * sim.model.stat.extent
    far = sim.model.vis.map.zfar * sim.model.stat.extent
    f = side / 2 / np.tan(np.deg2rad(sim.model.cam_fovy[k]) / 2)
    rot = sim.data.cam_xmat[k].reshape(3, 3)
    cam = sim.data.cam_xpos[k]
    r, g, b = rgb[::-1].astype(float).transpose(2, 0, 1)

    def backproject(mask):
        y, x = np.where(mask)
        z = near / (1 - depth[::-1][y, x].astype(float) * (1 - near / far))
        rays = np.column_stack(
            ((x + 0.5 - side / 2) / f, (side / 2 - y - 0.5) / f, -np.ones_like(z))
        )
        xyz = (rays * z[:, None]) @ rot.T + cam
        return xyz[
            (np.abs(xyz[:, :2]) < 0.26).all(axis=1)
            & (xyz[:, 2] > 0.808)
            & (xyz[:, 2] < 1.05)
        ]

    return {
        "red": backproject((r > 1.45 * g) & (r > 1.45 * b) & (r > 35)),
        "green": backproject((g > 1.25 * r) & (g > 1.25 * b) & (g > 30)),
        "blue": backproject((b > 1.32 * r) & (b > 1.32 * g) & (b > 35)),
    }


def handles(sim):
    parts = clouds(sim)
    faces = []
    for c in ("green", "blue"):
        p = parts[c]
        if len(p) < 60:
            raise ValueError("missing handle")
        face = p[np.abs(p[:, 2] - np.quantile(p[:, 2], 0.90)) < 0.002]
        if len(face) < 50:
            raise ValueError("incomplete handle")
        faces.append(face)
    # Fit the outboard edge of each bar. Finger targets are 15 mm inboard.
    centers = np.array([np.median(p[:, :2], axis=0) for p in faces])
    u = centers[1] - centers[0]
    u /= np.linalg.norm(u)
    v = np.array([-u[1], u[0]])
    result = []
    for sign, p in zip((-1, 1), faces):
        a = p[:, :2] @ (u * sign)
        b = p[:, :2] @ v
        lo, hi = np.quantile(b, [0.003, 0.997])
        if not 0.083 < hi - lo < 0.123:
            raise ValueError("partial handle width")
        center = (np.quantile(a, 0.997) - 0.0145) * sign * u + (lo + hi) * 0.5 * v
        result.append([*center, np.median(p[:, 2]) - 0.010])
    result = np.asarray(result)
    if not 0.30 < np.linalg.norm(result[0] - result[1]) < 0.32:
        raise ValueError("handle spacing")
    return result


def cube(parts, color):
    size = {"red": 0.04, "green": 0.05}[color]
    p = parts[color]
    xy = p[np.abs(p[:, 2] - (0.8 + size)) < 0.002, :2]
    if len(xy) < 25:
        raise ValueError("cube not visible")
    center, width, angle = cv2.minAreaRect(xy.astype(np.float32))
    if not all(0.75 * size < s < 1.2 * size for s in width):
        raise ValueError("partial cube")
    return np.array([*center, 0.8 + size / 2]), np.deg2rad(angle)
