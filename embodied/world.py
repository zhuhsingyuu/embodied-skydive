"""A MuJoCo Cartesian gripper. Only the fixture and scorer read object state."""

from __future__ import annotations

import asyncio
import io
import math
import time
from dataclasses import dataclass
from pathlib import Path

import mujoco as mj
import numpy as np
from PIL import Image, ImageDraw
from skydive_agent.types import ScreenFrame

PADS = {"A": (-0.165, 0.0), "B": (0.165, 0.0), "C": (0.0, 0.135)}
STAGE = (0.0, -0.117)
W, H = 384, 288
TICK = 0.01
OPEN = 0.052
HIGH = 0.122


@dataclass
class View:
    block: tuple[float, float] | None
    blocked: set[str]
    fingers: float
    tool: tuple[float, float, float]

    touch: tuple[float, float]

    def pad(self):
        if self.block is not None:
            for key, xy in PADS.items():
                if math.dist(xy, self.block) < 0.038:
                    return key
        return None

    def held(self):
        return (
            0.033 < self.fingers < 0.045
            and min(self.touch) > 0.4
            and self.tool[2] > 0.070
        )


class Table:
    @staticmethod
    def scene():
        return mj.MjModel.from_xml_path(str(Path(__file__).with_name("table.xml")))

    def initialize_blocks(self, seed, start):
        xy = PADS.get(start, STAGE) + np.random.default_rng(seed).uniform(
            -0.008, 0.008, 2
        )
        self.d.joint("block_joint").qpos[:2] = xy

    def __init__(self, seed: int, start: str):
        self.model = self.scene()
        self.tracking = "red"
        self.d = mj.MjData(self.model)
        self.renderer = mj.Renderer(self.model, height=H, width=W)
        self.fx = H / (2 * math.tan(math.radians(self.model.camera("top").fovy[0]) / 2))
        # Fixture initialization only. The free object evolves exclusively by contact afterwards.
        self.initialize_blocks(seed, start)
        self.d.joint("x").qpos[0] = -0.23
        self.d.joint("y").qpos[0] = 0.14
        self.d.joint("z").qpos[0] = HIGH
        self.d.qpos[3:5] = OPEN
        self.d.ctrl[:] = self.d.qpos[:5]
        mj.mj_forward(self.model, self.d)
        mj.mj_step(self.model, self.d, nstep=60)
        self.tick = asyncio.Event()
        self.on_step = None
        self.on_travel = None
        self.last_view = None

    def close(self):
        self.renderer.close()

    def insert_book(self, pad: str):
        self.d.mocap_pos[0, :2] = PADS[pad]
        mj.mj_forward(self.model, self.d)

    async def clock(self, realtime=True):
        """The world advances during API waits as well as during movements."""
        while True:
            started = time.monotonic()
            mj.mj_step(self.model, self.d, nstep=5)
            if self.on_step:
                self.on_step()
            self.tick.set()
            self.tick.clear()
            await asyncio.sleep(
                max(0.0, TICK - time.monotonic() + started) if realtime else 0
            )

    def project(self, xy):
        x, y = xy
        return round(W / 2 + x * self.fx / 0.9), round(H / 2 - y * self.fx / 0.9)

    def rgb(self, camera):
        self.renderer.update_scene(self.d, camera=camera)
        return self.renderer.render()

    def composite(self, top=None):
        if top is None:
            top = self.rgb("top")
        image = Image.fromarray(np.hstack([top, self.rgb("side")]))
        draw = ImageDraw.Draw(image)
        for key, xy in PADS.items():
            u, v = self.project(xy)
            draw.rounded_rectangle(
                (u - 9, v + 14, u + 9, v + 30), radius=4, fill="#163644"
            )
            draw.text((u, v + 22), key, fill="white", anchor="mm")
        return image

    def sense(self):
        # Unproject pixels of the selected top face using calibrated RGB + depth.
        rgb = self.rgb("top")
        self.renderer.enable_depth_rendering()
        try:
            depth = self.renderer.render()
        finally:
            self.renderer.disable_depth_rendering()
        red, green, blue = rgb.astype(np.int16).transpose(2, 0, 1)
        if self.tracking == "green":
            y, x = np.where((green > 80) & (green > red * 2) & (green > blue * 2))
        elif self.tracking == "red":
            y, x = np.where((red > 80) & (red > green * 2) & (red > blue * 2))
        else:
            raise ValueError("unknown object")
        block = None
        if len(x) > 35:
            z = depth[y, x]
            block = (
                float(np.median((x + 0.5 - W / 2) * z / self.fx)),
                float(np.median((H / 2 - y - 0.5) * z / self.fx)),
            )
        blocked = set()
        for key, xy in PADS.items():
            u, v = self.project(xy)
            patch = np.s_[v - 18 : v + 18, u - 18 : u + 18]
            if (blue[patch] > 1.8 * green[patch]).mean() > 0.25:
                blocked.add(key)
        self.last_view = View(
            block,
            blocked,
            float(sum(self.d.qpos[3:5]) - 0.016),
            tuple(float(q) for q in self.d.qpos[:3]),
            tuple(float(f) for f in self.d.sensordata),
        )
        return rgb, self.last_view

    def frame(self, seq):
        rgb, _ = self.sense()
        img = self.composite(rgb)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=91)
        return ScreenFrame(buf.getvalue(), *img.size, seq=seq)

    def hold(self):
        # Clear the current motion target, preserve grip force.
        self.d.ctrl[:3] = self.d.qpos[:3]

    async def glide(self, seconds, *, xy=None, height=None, gap=None, travel=False):
        target = self.d.ctrl.copy()
        if xy is not None:
            target[:2] = xy
        if height is not None:
            target[2] = height
        if gap is not None:
            target[3:] = gap
        if (
            not np.isfinite(target).all()
            or (target < self.model.actuator_ctrlrange[:, 0]).any()
            or (target > self.model.actuator_ctrlrange[:, 1]).any()
        ):
            raise ValueError("out of bounds motion")
        initial = self.d.ctrl.copy()
        count = round(seconds / TICK)
        for i in range(1, count + 1):
            s = i / count
            self.d.ctrl[:] = initial + (target - initial) * (s * s * (3 - 2 * s))
            await self.tick.wait()
            if travel and self.on_travel and i == count // 2:
                self.on_travel()
        for _ in range(12):
            await self.tick.wait()

    async def pick(self):
        _, view = self.sense()
        if view.block is None or view.fingers < 0.07:
            raise ValueError("no visible block or jaws not open")
        await self.glide(0.82, xy=view.block)
        await self.glide(0.45, height=0.005)
        await self.glide(0.24, gap=0.020)
        await self.glide(0.47, height=HIGH)
        if not self.sense()[1].held():
            raise ValueError("grasp not confirmed")

    async def place(self, xy, *, travel=True):
        if not self.sense()[1].held():
            raise ValueError("no held block")
        await self.glide(0.9, xy=xy, travel=travel)
        arrival = self.sense()[1]
        if not arrival.held():
            raise ValueError("lost grasp in transit")
        if any(PADS[p] == xy for p in arrival.blocked):
            raise ValueError("destination became occupied")
        await self.glide(0.5, height=0.006)
        before_release = self.sense()[1]
        if min(before_release.touch) < 0.4 or any(
            PADS[p] == xy for p in before_release.blocked
        ):
            raise ValueError("release guard failed")
        await self.glide(0.23, gap=OPEN)
        await self.glide(0.47, height=HIGH)

        await self.glide(0.8, xy=(-0.23, 0.14))

    def score(self, target, body="block"):
        """Privileged pose is used only here, after the agent has finished."""
        pos = self.d.body(body).xpos.copy()
        speed = np.linalg.norm(self.d.joint(body + "_joint").qvel[:3])
        distance = math.dist(pos[:2], PADS[target])
        return dict(
            target=target,
            position_m=pos.tolist(),
            error_mm=round(distance * 1000, 2),
            placed=bool(
                distance < 0.038
                and abs(pos[2] - 0.020) < 0.003
                and speed < 0.015
                and min(self.d.qpos[3:5]) > 0.045
            ),
        )
