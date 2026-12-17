"""Matched evaluation of independent Panda stack and coordinated lift baselines."""

import argparse
import csv
import os
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import robosuite as suite
from control import lift, stack
from vision import observe

MODES = ("rgbd", "fixed", "state", "lift", "lift_high", "lift_firm")


def make(dual):
    options = {"env_configuration": "single-arm-parallel"} if dual else {}
    return suite.make(
        "TwoArmLift" if dual else "Stack",
        robots=["Panda", "Panda"] if dual else "Panda",
        controller_configs=suite.load_controller_config(default_controller="OSC_POSE"),
        use_object_obs=False,
        use_camera_obs=False,
        has_renderer=False,
        has_offscreen_renderer=True,
        render_gpu_device_id=int(os.environ.get("MUJOCO_EGL_DEVICE_ID", "0")),
        control_freq=20,
        horizon=450,
        ignore_done=True,
        hard_reset=False,
        initialization_noise=None,
        **options,
    )


def reference(env, dual):
    if dual:
        return np.array([env._handle0_xpos, env._handle1_xpos]), None
    data = env.sim.data
    rotation = data.body_xmat[env.cubeA_body_id].reshape(3, 3)
    return (
        data.body_xpos[[env.cubeA_body_id, env.cubeB_body_id]].copy(),
        np.arctan2(rotation[1, 0], rotation[0, 0]),
    )


def score(env, dual, start, trace):
    end, _ = reference(env, dual)
    dz = (end - start)[:, 2] * 1000
    drift = np.linalg.norm(end[1, :2] - start[1, :2]) * 1000
    gap = np.linalg.norm(end[0, :2] - end[1, :2]) * 1000
    stable = all(trace[-10:]) and len(trace) >= 10
    return {
        "official": bool(env._check_success()),
        "stable": stable,
        "lift_a_mm": round(dz[0], 2),
        "lift_b_mm": round(dz[1], 2),
        "xy_offset_mm": None if dual else round(gap, 2),
        "base_shift_mm": None if dual else round(drift, 2),
    }


def trial(env, seed, mode, writer):
    dual = mode.startswith("lift")
    np.random.seed(seed)
    env.reset()
    trace = []

    def step(action):
        state, _, _, _ = env.step(action)
        trace.append(bool(env._check_success()))
        if writer:

            def camera(name):
                return env.sim.render(camera_name=name, width=480, height=384)[::-1]

            other = "sideview" if dual else "robot0_eye_in_hand"
            writer.send(np.hstack([camera("agentview"), camera(other)]).tobytes())
        return {k: v for k, v in state.items() if k.endswith(("_eef_pos", "_eef_quat"))}

    for _ in range(12):
        state = step(np.tile([0, 0, 0, 0, 0, 0, -1], 2 if dual else 1))
    start, angle = reference(env, dual)
    row = {
        "seed": seed,
        "mode": mode,
        "a_x_mm": round(start[0, 0] * 1000, 3),
        "a_y_mm": round(start[0, 1] * 1000, 3),
        "b_x_mm": round(start[1, 0] * 1000, 3),
        "b_y_mm": round(start[1, 1] * 1000, 3),
        "yaw_deg": None if dual else round(np.degrees(angle), 3),
        "vision_error_mm": None,
        "grasp_deg": None,
        "status": "ok",
    }
    if dual:
        lift(
            step,
            state,
            start.copy(),
            0.20 if mode == "lift_high" else 0.16,
            0.4 if mode == "lift_firm" else 0.2,
        )
    else:
        try:
            if mode == "state":
                a, b, rot = *start, angle
            else:
                a, b, rot = observe(env.sim)
                error = np.linalg.norm(np.array([a, b]) - start, axis=1).max()
                row["vision_error_mm"] = round(error * 1000, 3)
        except ValueError:
            row["status"] = "perception"
        else:
            row["grasp_deg"] = round(stack(step, state, a, b, rot, mode != "fixed"), 2)
    row.update(score(env, dual, start, trace))
    row["steps"] = len(trace)
    row["last_ten"] = "".join("1" if ok else "0" for ok in trace[-10:])
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=301)
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("--record", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.count < 1 or len(set(args.modes)) != len(args.modes):
        parser.error("use a positive count and unique modes")
    args.out.mkdir(parents=True, exist_ok=False)
    rows = []
    with (args.out / "rows.csv").open("w", newline="") as fp:
        for mode in args.modes:
            env = make(mode.startswith("lift"))
            hits = 0
            try:
                for seed in range(args.seed, args.seed + args.count):
                    writer = None
                    if args.record:
                        name = args.out / f"{mode}-{seed}.mp4"
                        writer = imageio_ffmpeg.write_frames(
                            str(name),
                            (960, 384),
                            fps=20,
                            codec="libx264",
                            output_params=["-threads", "2", "-movflags", "+faststart"],
                        )
                        writer.send(None)
                    try:
                        row = trial(env, seed, mode, writer)
                    finally:
                        if writer:
                            writer.close()
                    if not rows:
                        csv_writer = csv.DictWriter(
                            fp, fieldnames=list(row), lineterminator="\n"
                        )
                        csv_writer.writeheader()
                    csv_writer.writerow(row)
                    fp.flush()
                    hits += row["stable"]
                    rows.append(row)
                print(mode, hits, "/", args.count, flush=True)
            finally:
                env.close()


if __name__ == "__main__":
    main()
