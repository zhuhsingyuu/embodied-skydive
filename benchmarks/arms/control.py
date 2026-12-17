"""20 Hz Cartesian feedback. No access to simulator object state in these functions."""

import numpy as np
from robosuite.utils.transform_utils import quat2mat


def yaw(quaternion):
    rotation = quat2mat(quaternion)
    return np.arctan2(rotation[1, 0], rotation[0, 0])


def command(state, targets, grip, angle=None, speed=0.45):
    actions = []
    for i, target in enumerate(targets):
        delta = np.clip((target - state[f"robot{i}_eef_pos"]) * 18, -speed, speed)
        current = yaw(state[f"robot{i}_eef_quat"])
        error = (
            0 if angle is None else (angle - current + np.pi / 2) % np.pi - np.pi / 2
        )
        actions.extend([*delta, 0, 0, np.clip(error * 2, -0.23, 0.23), grip])
    return np.array(actions)


def move(step, state, targets, grip, n, angle=None, speed=0.45):
    for _ in range(n):
        state = step(command(state, targets, grip, angle, speed))
    return state


def grasp_axis(source, target, angle, adapt=True):
    # Keep the jaw opening direction away from the other cube when possible.
    angle = (angle + np.pi / 4) % (np.pi / 2) - np.pi / 4
    if adapt:
        d = target[:2] - source[:2]
        angle = min(
            [angle, angle + np.pi / 2],
            key=lambda a: abs(-np.sin(a) * d[0] + np.cos(a) * d[1]),
        )
    return angle


def stack(step, state, source, target, angle, adapt):
    angle = grasp_axis(source, target, angle, adapt)
    path = [
        (source, 0.115, -1, 46, 0.45),
        (source, 0.002, -1, 34, 0.25),
        (source, 0.002, 1, 18, 0.16),
        (source, 0.145, 1, 35, 0.30),
        (target, 0.142, 1, 36, 0.36),
        (target, 0.051, 1, 32, 0.20),
        (target, 0.051, -1, 16, 0.18),
        (target, 0.152, -1, 32, 0.35),
    ]
    for point, height, grip, n, speed in path:
        state = move(step, state, [point + [0, 0, height]], grip, n, angle, speed)
    move(step, state, [state["robot0_eef_pos"]], -1, 20)
    return np.degrees(angle)


def align_handles(handles):
    # State baseline. Offset the target to keep each finger clear of the rim.
    direction = handles[1] - handles[0]
    direction /= np.linalg.norm(direction)
    angle = np.arctan2(direction[1], direction[0]) - np.pi / 2
    points = handles + np.array([-0.005, 0.005])[:, None] * direction
    return points, angle


def lift(step, state, handles, height, hold_cap):
    points, angle = align_handles(handles)
    state = move(step, state, points + [0, 0, 0.125], -1, 55, angle, 0.34)
    state = move(step, state, points - [0, 0, 0.003], -1, 40, angle, 0.23)
    state = move(step, state, points - [0, 0, 0.003], 1, 22, angle, 0.34)
    for h in np.linspace(0.002, height, 52):
        state = move(step, state, points + [0, 0, h], 1, 1, angle, 0.15)
    move(step, state, points + [0, 0, height], 1, 30, angle, hold_cap)
