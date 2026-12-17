"""Pinned LIBERO tasks, with numerical initial states read without PyTorch."""

import codecs
import io
import os
import pickle
import zipfile
from pathlib import Path

import numpy as np
from libero.libero import get_libero_path
from libero.libero.envs import OffScreenRenderEnv

SUITES = ("libero_spatial", "libero_object", "libero_goal", "libero_10")


class StateReader(pickle.Unpickler):
    def find_class(self, module, name):
        allowed = {
            ("numpy.core.multiarray", "_reconstruct"): np.core.multiarray._reconstruct,
            ("numpy", "ndarray"): np.ndarray,
            ("numpy", "dtype"): np.dtype,
            ("_codecs", "encode"): codecs.encode,
        }
        if (module, name) not in allowed:
            raise pickle.UnpicklingError("not an array archive")
        return allowed[module, name]


def tasks():
    for suite in SUITES:
        files = sorted((Path(get_libero_path("bddl_files")) / suite).glob("*.bddl"))
        if len(files) != 10:
            raise RuntimeError("expected 10 task definitions")
        yield from files


def states(file):
    path = (
        Path(get_libero_path("init_states"))
        / file.parent.name
        / (file.stem + ".pruned_init")
    )
    with zipfile.ZipFile(path) as z:
        (name,) = [n for n in z.namelist() if n.endswith("/data.pkl")]
        values = np.asarray(StateReader(io.BytesIO(z.read(name))).load())
    if values.ndim != 2 or len(values) < 5 or not np.isfinite(values).all():
        raise ValueError("invalid states")
    return values


def make(file):
    return OffScreenRenderEnv(
        bddl_file_name=str(file),
        control_freq=20,
        hard_reset=False,
        use_camera_obs=False,
        render_gpu_device_id=int(os.getenv("MUJOCO_EGL_DEVICE_ID", "0")),
    )


def reset(env, state):
    env.seed(7)
    np.random.seed(7)
    env.reset()
    if env.get_sim_state().shape != state.shape:
        raise ValueError("state shape mismatch")
    obs = env.set_init_state(state.copy())
    for _ in range(10):
        obs, *_ = env.step(np.r_[np.zeros(6), -1.0])
    return obs


def objects(obs):
    return {
        k[:-4]: v.copy()
        for k, v in obs.items()
        if k.endswith("_pos") and not k.startswith("robot") and "_to_robot" not in k
    }


def sites(env):
    return {
        k: env.sim.data.get_site_xpos(k).copy()
        for k in env.sim.model.site_names
        if k.endswith(
            (
                "contain_region",
                "cook_region",
                "top_side",
                "heating_region",
                "top_region",
                "bottom_region",
                "middle_region",
                "stove_front_region",
                "plate_right_region",
            )
        )
    }


def scene(env, obs):
    points = {**sites(env), **objects(obs)}
    return {k: np.round(v, 3).tolist() for k, v in sorted(points.items())}


def image(env):
    return env.sim.render(camera_name="agentview", width=384, height=384)[::-1].copy()


if __name__ == "__main__":
    import argparse
    import hashlib
    import json

    from PIL import Image

    p = argparse.ArgumentParser()
    p.add_argument("out", type=Path)
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    args = p.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    for i, file in enumerate(tasks()):
        if i % args.lanes != args.lane:
            continue
        env = make(file)
        try:
            for j, start in enumerate(states(file)[:5]):
                name = f"{i:02d}-{j}"
                obs = reset(env, start)
                snap = image(env)
                if snap.std() < 5 or env.check_success():
                    raise ValueError(name)
                Image.fromarray(snap).save(args.out / (name + ".jpg"), quality=88)
                row = {
                    "task": file.stem,
                    "suite": file.parent.name,
                    "index": j,
                    "language": env.language_instruction,
                    "initial_sha256": hashlib.sha256(start.tobytes()).hexdigest(),
                    "points": scene(env, obs),
                }
                (args.out / (name + ".json")).write_text(json.dumps(row))
                print(name, flush=True)
        finally:
            env.close()
