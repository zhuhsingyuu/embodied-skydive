"""Evaluate cached skill plans against the official LIBERO simulator predicates."""

import argparse
import hashlib
import json
import time
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from control import command
from libero_env import image, make, objects, reset, sites, states, tasks


class Finished(Exception):
    pass


class Controller:
    def __init__(self, env, state, writer):
        self.env = env
        self.obs = state
        self.writer = writer
        self.trace = []
        self.attempts = []
        self.hit = None

    def move(self, xyz, grip, n, speed=0.64, angle=0.0):
        if not np.isfinite(xyz).all() or max(abs(xyz[0]), abs(xyz[1])) > 0.62:
            raise ValueError("workspace")
        for _ in range(n):
            a = command(self.obs, [xyz], grip, angle, speed)
            self.obs, _, _, _ = self.env.step(a)
            self.trace.append(bool(self.env.check_success()))
            if self.writer and len(self.trace) % 2 == 0:
                self.writer.send(image(self.env).tobytes())
            if self.hit is None and self.trace[-1]:
                self.hit = len(self.trace)
            if (self.hit and len(self.trace) >= self.hit + 10) or len(
                self.trace
            ) >= 550:
                raise Finished

    def pick(self, name, dest, offset):
        parts = objects(self.obs)
        targets = {**sites(self.env), **parts}
        if name not in parts or dest not in targets or name == dest:
            raise ValueError("invalid target")
        start = parts[name]
        target = targets[dest].copy()
        # Estimate the thin horizontal axis from collision geometry for rectangular packages.
        sim = self.env.sim
        verts = []
        for gid, bid in enumerate(sim.model.geom_bodyid):
            if (
                sim.model.body_id2name(bid) != name + "_main"
                or sim.model.geom_group[gid] != 0
            ):
                continue
            rot = sim.data.geom_xmat[gid].reshape(3, 3)
            dist = rot * sim.model.geom_size[gid]
            verts.extend(sim.data.geom_xpos[gid] + np.vstack((dist.T, -dist.T)))
        angle = 0.0
        grasp = start.copy()
        if len(verts):
            v = np.asarray(verts)
            axis = np.linalg.eigh(np.cov(v[:, :2].T))[1][:, -1]
            angle = np.arctan2(axis[1], axis[0])
            lo, hi = v[:, 2].min(), v[:, 2].max()
            grasp[2] = max(lo + 0.014, (lo + hi) / 2)
        if "bowl" in name or "mug" in name:
            angle = 0.0
            grasp = start + [0, -0.044 if "bowl" in name else -0.033, 0.036]
        elif "wine" in name:
            grasp = start + [0, 0, 0.083]
        elif "soup" in name or "sauce" in name or "ketchup" in name:
            angle = 0.0
        if "basket" in dest:
            target[0] += offset
            if dest.endswith("_1"):
                target[2] += 0.073
        drop = target + (grasp - start)
        drop[2] += 0.11 if "basket" in dest else 0.068
        high = max(grasp[2] + 0.16, drop[2] + 0.07)
        overhead = grasp.copy()
        overhead[2] = high
        transit = drop.copy()
        transit[2] = high
        self.move(overhead, -1, 33, 0.7, angle)
        self.move(grasp, -1, 32, 0.45, angle)
        self.move(grasp, 1, 13, 0.23, angle)
        self.move(overhead, 1, 32, 0.5, angle)
        self.attempts.append(
            round(float((objects(self.obs)[name][2] - start[2]) * 1000), 1)
        )
        self.move(transit, 1, 41, 0.68, angle)
        self.move(drop, 1, 24, 0.35, angle)
        self.move(drop, -1, 12, 0.18, angle)
        self.move(transit, -1, 26, 0.5, angle)

    def push(self, name, dest):
        if name != "plate_1" or dest != "main_table_stove_front_region":
            raise ValueError("push target")
        p = objects(self.obs)[name]
        end = sites(self.env)[dest]
        z = p[2] + 0.011
        self.move([p[0], p[1], z + 0.23], 1, 53)
        self.move([p[0], p[1], z], 1, 49, 0.31)
        self.move([p[0], end[1] + 0.025, z], 1, 105, 0.41)
        p = objects(self.obs)[name]
        self.move([p[0], p[1], z + 0.075], 1, 32)
        self.move([p[0], p[1], z], 1, 31, 0.2)
        self.move([end[0] - 0.016, end[1], z], 1, 90, 0.35)
        self.move([end[0], end[1], z + 0.1], 1, 29)

    def fixture(self, verb, name):
        if name not in sites(self.env):
            raise ValueError("unknown fixture")
        p = sites(self.env)[name]
        if verb == "turn" and "stove" in name:
            sim = self.env.sim
            j = sim.model.joint_name2id("flat_stove_1_button")
            center = sim.data.xanchor[j].copy()
            self.move(center + [0.068, -0.04, 0.16], 1, 53)
            self.move(center + [0.068, -0.04, 0.02], 1, 35, 0.27)
            for t in np.linspace(-0.48, 1.95, 80):
                self.move(
                    center + [0.058 * np.cos(t), 0.058 * np.sin(t), 0.015], 1, 1, 0.24
                )
        elif "cabinet" in name and verb in ("close", "open"):
            direction = 1 if "wooden" in name else -1
            knob = p + [0.005, 0.112 * direction, -0.006]
            if verb == "open":
                self.move(knob + [0, 0, 0.17], -1, 50)
                self.move(knob, -1, 42, 0.28)
                self.move(knob, 1, 15, 0.2)
                self.move(knob + [0, 0.16 * direction, 0], 1, 58, 0.26)
                self.move(knob + [0, 0.16 * direction, 0.14], -1, 36)
            else:
                self.move(knob + [0, 0.06 * direction, 0.14], 1, 40)
                self.move(knob + [0, 0.06 * direction, 0], 1, 36)
                self.move(knob - [0, 0.13 * direction, 0], 1, 65, 0.25)
        elif verb == "close" and "microwave" in name:
            self.move(p + [-0.22, -0.15, 0.12], 1, 55)
            self.move(p + [-0.25, -0.12, 0.015], 1, 43)
            self.move(p + [-0.04, 0, 0.015], 1, 55, 0.35)
        else:
            raise ValueError("fixture action")

    def execute(self, plan):
        count = 0
        for verb, *args in plan:
            if verb == "place":
                self.pick(
                    *args,
                    offset=0 if len(plan) == 1 else (-0.045 if count == 0 else 0.045),
                )
                count += 1
            elif verb == "push":
                self.push(*args)
            else:
                self.fixture(verb, *args)


def evaluate(env, initial, entry, record):
    t = time.monotonic()
    if hashlib.sha256(initial.tobytes()).hexdigest() != entry["initial_sha256"]:
        raise ValueError("state mismatch")
    obs = reset(env, initial)
    if env.check_success():
        raise ValueError("already solved")
    writer = None
    if record:
        writer = imageio_ffmpeg.write_frames(
            str(record),
            (384, 384),
            fps=10,
            codec="libx264",
            output_params=["-threads", "1"],
        )
        writer.send(None)
    ctl = Controller(env, obs, writer)
    status = entry["status"]
    try:
        ctl.execute(entry["plan"])
    except Finished:
        pass
    except ValueError:
        status = "rejected"
    finally:
        if writer:
            writer.close()
    trace = ctl.trace
    passed = ctl.hit is not None
    if passed:
        status = "success"
    elif status == "ok":
        status = "no_lift" if ctl.attempts and min(ctl.attempts) < 30 else "goal_missed"
    return dict(
        **entry,
        outcome=status,
        success=passed,
        stable=bool(len(trace) >= 10 and all(trace[-10:])),
        hit=ctl.hit,
        lifts_mm=ctl.attempts,
        steps=len(trace),
        seconds=round(time.monotonic() - t, 3),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("plans", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    p.add_argument("--record", nargs="*", default=[])
    p.add_argument("--tasks", nargs="+", type=int)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for i, file in enumerate(tasks()):
        if i % args.lanes != args.lane or (args.tasks and i not in args.tasks):
            continue
        env = make(file)
        try:
            for j, initial in enumerate(states(file)[:5]):
                name = f"{i:02d}-{j}"
                row = json.loads((args.plans / (name + ".json")).read_text())
                if (row["task"], row["index"]) != (file.stem, j):
                    raise ValueError("wrong task")
                dest = args.out / (name + ".json")
                if dest.exists():
                    raise FileExistsError(dest)
                trial = evaluate(
                    env,
                    initial,
                    row,
                    dest.with_suffix(".mp4") if name in args.record else None,
                )
                dest.write_text(json.dumps(trial))
                print(
                    name,
                    trial["outcome"],
                    trial["lifts_mm"],
                    trial["steps"],
                    flush=True,
                )
        finally:
            env.close()


if __name__ == "__main__":
    main()
