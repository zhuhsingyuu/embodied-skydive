"""Evaluate both cube placements and dual-arm RGB-D handle localization."""

import argparse
import json
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from control import grasp_axis, lift, move
from run import make, reference
from targets import clouds, cube, handles


def trial(env, seed, kind, writer=None):
    dual = kind == "handles"
    np.random.seed(seed)
    env.reset()
    trace = []
    contacts = []

    def step(action):
        obs, *_ = env.step(action)
        if writer and len(trace) % 2 == 0:
            cameras = ["agentview", "sideview" if dual else "robot0_eye_in_hand"]
            writer.send(
                np.hstack(
                    [
                        env.sim.render(camera_name=k, width=384, height=288)[::-1]
                        for k in cameras
                    ]
                ).tobytes()
            )
        trace.append(bool(env._check_success()))
        # State is held by the evaluator only. The policy sees the arm and calibrated images.
        contacts.append(reference(env, dual)[0].copy())
        return {k: v for k, v in obs.items() if k.endswith(("_eef_pos", "_eef_quat"))}

    for _ in range(12):
        state = step(np.tile([0, 0, 0, 0, 0, 0, -1], 2 if dual else 1))
    start = contacts[-1]
    row = {"seed": seed, "kind": kind, "passed": False}
    try:
        if dual:
            perceived = handles(env.sim)
            lift(step, state, perceived, 0.16, 0.4)
            error = np.linalg.norm(perceived - start, axis=1).max()
            row.update(
                max_error_mm=round(float(error * 1000), 3),
                last_ten="".join(map(str, map(int, trace[-10:]))),
                passed=all(trace[-10:]),
            )
        else:
            side = 1 if seed % 2 else -1
            pads = np.array([[0, 0.17 * side, 0.82], [0, -0.17 * side, 0.825]])
            order = [1, 0] if seed % 4 >= 2 else [0, 1]
            row.update(
                first=("red", "green")[order[0]],
                red_side="right" if side > 0 else "left",
            )
            for stage, i in enumerate(order):
                for camera in ("agentview", "birdview", "sideview"):
                    parts = clouds(env.sim, camera=camera)
                    try:
                        src, angle = cube(parts, ("red", "green")[i])
                        other = (
                            pads[1 - i]
                            if stage
                            else cube(parts, ("green", "red")[i])[0]
                        )
                        break
                    except ValueError:
                        continue
                else:
                    raise ValueError("cube occluded")
                angle = grasp_axis(src, other, angle)
                target = pads[i]
                for pt, dz, grip, n, speed in (
                    (src, 0.12, -1, 50, 0.45),
                    (src, 0.003, -1, 38, 0.25),
                    (src, 0.003, 1, 20, 0.2),
                    (src, 0.152, 1, 38, 0.34),
                    (target, 0.15, 1, 51, 0.4),
                    (target, 0.005, 1, 42, 0.23),
                    (target, 0.005, -1, 17, 0.18),
                    (target, 0.15, -1, 36, 0.34),
                ):
                    state = move(step, state, [pt + [0, 0, dz]], grip, n, angle, speed)
            errors = np.linalg.norm(np.array(contacts[-10:]) - pads, axis=2).max(axis=0)
            heights = np.array(contacts)[:, :, 2].max(axis=0) - start[:, 2]
            row.update(
                red_mm=round(1000 * float(errors[0]), 2),
                green_mm=round(1000 * float(errors[1]), 2),
                min_lift_mm=round(1000 * float(min(heights)), 2),
                passed=bool(max(errors) < 0.02 and min(heights) > 0.07),
            )
    except ValueError as exc:
        row["failure"] = str(exc)
    row.update(steps=len(trace))
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=["sort", "handles"])
    p.add_argument("out", type=Path)
    p.add_argument("--seed", type=int, default=1600)
    p.add_argument("--count", type=int, default=40)
    p.add_argument("--record", action="store_true")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    env = make(args.kind == "handles")
    try:
        for seed in range(args.seed, args.seed + args.count):
            dest = args.out / f"{args.kind}-{seed}.json"
            if dest.exists():
                raise FileExistsError(dest)
            writer = None
            if args.record and seed == args.seed:
                writer = imageio_ffmpeg.write_frames(
                    str(dest.with_suffix(".mp4")),
                    (768, 288),
                    fps=10,
                    codec="libx264",
                    output_params=["-threads", "1"],
                )
                writer.send(None)
            try:
                row = trial(env, seed, args.kind, writer)
            finally:
                if writer:
                    writer.close()
            dest.write_text(json.dumps(row))
            print(row, flush=True)
    finally:
        env.close()


if __name__ == "__main__":
    main()
