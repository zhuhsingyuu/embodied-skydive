"""MuJoCo: same start and target change, with and without a new command."""

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import gym
import mujoco as mj
import numpy as np
from scipy.spatial.transform import Rotation


def vehicle(air):
    if air:
        body = """<body name="vehicle" pos="0 0 1"><freejoint/>
        <geom type="box" size=".13 .13 .044" mass="1"/>
        <site name="a" pos=".14 .14 0"/><site name="b" pos="-.14 .14 0"/>
        <site name="c" pos="-.14 -.14 0"/><site name="d" pos=".14 -.14 0"/></body>"""
        motors = "".join(
            f'<motor site="{k}" gear="0 0 1 0 0 {sign * 0.014}" ctrllimited="true" ctrlrange="0 6"/>'
            for k, sign in zip("abcd", (1, -1, 1, -1))
        )
    else:
        body = """<body name="vehicle" pos="0 0 .078"><freejoint/>
        <geom type="box" size=".13 .095 .036" mass="1.4"/>
        <geom type="sphere" size=".03" pos="-.115 0 -.045" friction=".015 .001 .001" priority="2" mass=".05"/>
        <geom type="sphere" size=".03" pos=".115 0 -.045" friction=".015 .001 .001" priority="2" mass=".05"/>"""
        motors = ""
        for i, s in enumerate((-1, 1)):
            body += f"""<body pos="0 {s * 0.12} 0"><joint name="wheel{i}" type="hinge" axis="0 1 0" damping=".005"/>
            <geom type="cylinder" size=".075 .019" quat=".7071 .7071 0 0" mass=".18"/></body>"""
            motors += f'<velocity joint="wheel{i}" kv="0.35" ctrllimited="true" ctrlrange="-13 13"/>'
        body += "</body>"
    text = f"""<mujoco><option timestep=".004" integrator="implicitfast"/>
    <worldbody><geom type="plane" size="6 6 .1"/>
    <geom name="post" type="cylinder" pos="1.15 0 0.8" size=".22 .8"/>
    {body}</worldbody><actuator>{motors}</actuator></mujoco>"""
    return mj.MjModel.from_xml_string(text)


def fly(d, goal):
    desired = np.clip(4 * (goal - d.qpos[:3]) - 3.6 * d.qvel[:3], -3.0, 3.0)
    desired[2] += 9.81
    rot = Rotation.from_quat(d.qpos[[4, 5, 6, 3]])
    z = desired / np.linalg.norm(desired)
    y = np.cross(z, [1.0, 0.0, 0.0])
    y /= np.linalg.norm(y)
    target = Rotation.from_matrix(np.column_stack((np.cross(y, z), y, z)))
    error = (rot.inv() * target).as_rotvec()
    torque = 1.45 * error - 0.19 * d.qvel[3:6]
    a, b, c = torque / np.array([0.14, 0.14, 0.014])
    thrust = desired @ rot.as_matrix()[:, 2]
    d.ctrl[:] = np.clip(
        (thrust + np.array([a - b + c, a + b - c, -a + b + c, -a - b - c])) / 4, 0, 6
    )


def drive(d, goal):
    delta = goal[:2] - d.qpos[:2]
    yaw = Rotation.from_quat(d.qpos[[4, 5, 6, 3]]).as_euler("xyz")[2]
    err = (np.arctan2(delta[1], delta[0]) - yaw + np.pi) % (2 * np.pi) - np.pi
    v = min(0.75, 2.7 * np.linalg.norm(delta)) * max(0, np.cos(err))
    omega = np.clip(4 * err, -4, 4)
    if np.linalg.norm(delta) < 0.025:
        v = omega = 0.0
    d.ctrl[:] = (v + np.array([1, -1]) * 0.12 * omega) / 0.075


def navigate(model, seed, air, correct):
    rng = np.random.default_rng(seed)
    d = mj.MjData(model)
    d.qpos[1] = rng.uniform(-0.12, 0.12)
    sign = 1 if seed % 2 else -1
    offset = rng.uniform(0.75, 1.0)
    height = rng.uniform(0.82, 1.35) if air else 0.0
    switch = rng.uniform(0.38, 0.61)
    target = np.array([2.32, -sign * offset, height])
    post = model.geom("post").id
    touch = False
    errors = []
    samples = []
    via = True
    for i in range(1750):
        if i % 5 == 0:
            side = -sign if correct and d.time >= switch else sign
            if d.qpos[0] > 1.10:
                via = False
            goal = np.array(
                [1.19 if via else 2.32, side * (0.87 if via else offset), height]
            )
            if air and via and d.qpos[1] * side < 0.56:
                # Establish lateral clearance before crossing the obstacle plane.
                goal[0] = 0.42
            (fly if air else drive)(d, goal)
        mj.mj_step(model, d)
        touch = touch or any(post in (c.geom1, c.geom2) for c in d.contact)
        if air and d.qpos[2] < 0.22:
            touch = True
        dim = 3 if air else 2
        errors.append(float(np.linalg.norm(d.qpos[:dim] - target[:dim])))
        if i % 50 == 0:
            samples.append(d.qpos[:3].round(4).tolist())
    err = max(errors[-125:])
    return {
        "passed": bool(not touch and err < 0.10),
        "max_final_m": round(err, 4),
        "contact": touch,
        "change_s": round(switch, 4),
        "path": samples,
        "goal": target.tolist(),
    }


def humanoid():
    src = Path(gym.__file__).parent / "envs/mujoco/assets/humanoid.xml"
    root = ET.parse(src).getroot()
    torso = root.find(".//body[@name='torso']")
    torso.remove(torso.find("joint[@name='root']"))
    for tag in ["keyframe", "tendon"]:
        node = root.find(tag)
        if node is not None:
            root.remove(node)
    root.find("size").set("nkey", "0")
    return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))


def reach(model, seed, correct):
    rng = np.random.default_rng(seed)
    d = mj.MjData(model)
    fk = mj.MjData(model)
    arm = "right" if seed % 2 else "left"
    joints = [arm + "_" + n for n in ("shoulder1", "shoulder2", "elbow")]
    q = [model.joint(n).qposadr[0] for n in joints]
    v = [model.joint(n).dofadr[0] for n in joints]
    a = [model.actuator(n).id for n in joints]
    hand = model.geom(arm + "_hand").id
    swing = rng.uniform(0.32, 0.56)
    initial = np.array([swing, 0.17, -0.43])
    revised = np.array([-swing, -0.24, -0.69])
    fk.qpos[q] = revised
    mj.mj_forward(model, fk)
    target = fk.geom_xpos[hand].copy()
    switch = rng.uniform(0.28, 0.47)
    errors = []
    samples = []
    for i in range(800):
        command = revised if correct and d.time >= switch else initial
        tau = (
            75 * (command - d.qpos[q])
            - 4 * d.qvel[v]
            + d.qfrc_bias[v]
            - d.qfrc_passive[v]
        )
        d.ctrl[a] = np.clip(tau / model.actuator_gear[a, 0], -0.4, 0.4)
        mj.mj_step(model, d)
        errors.append(float(np.linalg.norm(d.geom_xpos[hand] - target)))
        if i % 20 == 0:
            samples.append(d.geom_xpos[hand].round(4).tolist())
    err = max(errors[-167:])
    return {
        "passed": bool(err < 0.035),
        "max_final_m": round(err, 4),
        "arm": arm,
        "change_s": round(switch, 4),
        "path": samples,
        "goal": target.tolist(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path)
    p.add_argument("--seed", type=int, default=1800)
    p.add_argument("--count", type=int, default=20)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for case in ("humanoid", "rover", "quad"):
        model = humanoid() if case == "humanoid" else vehicle(case == "quad")
        for seed in range(args.seed, args.seed + args.count):
            for correct in (False, True):
                path = args.out / f"{case}-{seed}-{int(correct)}.json"
                if path.exists():
                    raise FileExistsError(path)
                row = (
                    reach(model, seed, correct)
                    if case == "humanoid"
                    else navigate(model, seed, case == "quad", correct)
                )
                row.update(case=case, seed=seed, correct=correct)
                path.write_text(json.dumps(row, allow_nan=False))
                print(
                    case,
                    seed,
                    correct,
                    row["passed"],
                    row["max_final_m"],
                    row.get("contact"),
                    flush=True,
                )


if __name__ == "__main__":
    main()
