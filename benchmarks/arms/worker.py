"""Headless 20 Hz servo worker. The host supplies validated skills over stdio."""

import base64
import json
import sys
from collections import deque

import cv2
import imageio_ffmpeg
import numpy as np
from control import align_handles, command, grasp_axis
from run import make, reference
from targets import handles
from vision import scan

COVER = """<body name="cover" mocap="true" pos="0 0 -1">
<geom group="1" type="box" size=".040 .040 .012" rgba=".04 .12 1 1"/>
</body>"""


class Servo:
    def __init__(self, case, seed, record, multi=True, visual_handles=False):
        self.multi = multi
        self.case = case
        self.blackout = 24 + 12 * (seed % 4) if case == "search" else 0
        self.dual = case.startswith("dual")
        self.env = make(self.dual)
        if case in ("block", "clear"):
            self.env.reset_from_xml_string(
                self.env.model.get_xml().replace("</worldbody>", COVER + "</worldbody>")
            )
        np.random.seed(seed)
        self.env.reset()
        self.jaw = -1
        self.tick = 0
        self.queue = deque()
        self.archive = {}
        self.active = None
        self.phase = "open"
        self.angle = None
        self.fired = False
        self.remove = None
        self.tracker = None
        self.fallbacks = 0
        self.video = None
        self.stability = deque(maxlen=10)
        self.contact = False
        self.last_seen = -1
        self.holding = False
        self.waypoint = None
        if record:
            self.video = imageio_ffmpeg.write_frames(
                record,
                (768, 288),
                fps=10,
                codec="libx264",
                output_params=["-threads", "2", "-movflags", "+faststart"],
            )
            self.video.send(None)
        for _ in range(12):
            self.state, *_ = self.env.step(
                np.tile([0, 0, 0, 0, 0, 0, -1], 2 if self.dual else 1)
            )
        # Scoring only, except for the original dual-arm state baseline.
        self.initial, _ = reference(self.env, self.dual)
        if self.dual:
            estimates = handles(self.env.sim) if visual_handles else self.initial.copy()
            self.handles, self.angle = align_handles(estimates)
        else:
            _, self.src, self.base, angle, _ = scan(self.env.sim)
            if self.src is None or self.base is None:
                raise ValueError("initial RGB-D localization")
            self.angle = grasp_axis(self.src, self.base, angle)
        self.anchor = self.xyz()

    def xyz(self):
        return np.array(
            [self.state[f"robot{i}_eef_pos"] for i in range(2 if self.dual else 1)]
        )

    def freeze(self):
        self.holding = True
        self.queue.clear()
        self.active = None
        self.anchor = self.xyz()

    def inject(self):
        # Test fixture only. The controller reacts to subsequent pixels.
        sim = self.env.sim
        if self.case == "shift":
            name = self.env.cubeB.joints[0]
            q = sim.data.get_joint_qpos(name).copy()
            q[:2] = [0.085 if q[0] < 0 else -0.085, 0.068 if q[1] < 0 else -0.068]
            sim.data.set_joint_qpos(name, q)
            sim.data.set_joint_qvel(name, np.zeros(6))
        elif self.case in ("block", "clear"):
            sim.data.set_mocap_pos("cover", np.r_[self.base[:2], 0.867])
            if self.case == "clear":
                self.remove = self.tick + 18
        sim.forward()

    def camera(self):
        sim = self.env.sim

        def rgb(name):
            return sim.render(camera_name=name, width=384, height=288)[::-1]

        seen = False
        blocked = False
        if self.tick < self.blackout:
            pair = np.zeros((288, 768, 3), dtype=np.uint8)
        elif self.dual:
            pair = np.hstack([rgb("agentview"), rgb("sideview")])
        else:
            view, red, green, _, blocked = scan(sim, 512)
            if red is not None and self.phase == "open":
                self.archive[self.tick] = red
            if (
                green is None
                and not blocked
                and self.multi
                and self.phase in ("held", "closed")
                and self.tick - self.last_seen > 8
            ):
                # Request a fresh observation from a second calibrated camera when occluded.
                for name in ("birdview", "sideview"):
                    _, _, green, _, _ = scan(sim, 768, name=name)
                    if green is not None:
                        self.fallbacks += 1
                        break
            if green is not None and not blocked:
                self.last_seen = self.tick
                self.tracker = green
                seen = True
            pair = np.hstack([cv2.resize(view, (384, 288)), rgb("robot0_eye_in_hand")])
        if self.video:
            self.video.send(pair.tobytes())
        jpg = cv2.imencode(".jpg", pair[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 88])[1]
        return {
            "jpeg": base64.b64encode(jpg).decode("ascii"),
            "blocked": bool(blocked),
            "seen": seen,
            "offline": self.tick < self.blackout,
            "green_y_mm": round(float(self.tracker[1]) * 1000, 2) if seen else None,
        }

    def skill(self, verb, seq=None):
        if self.active:
            raise ValueError("busy")
        self.holding = False
        self.active = verb
        self.age = 0

        def segment(position, dz, grip, n, speed=0.45):
            target = np.atleast_2d(position) + [0, 0, dz]
            if (
                not np.isfinite(target).all()
                or np.max(np.abs(target[:, :2])) > 0.36
                or (not self.dual and not 0.81 < target[0, 2] < 1.1)
            ):
                raise ValueError("workspace")
            self.queue.extend([(target, grip, speed)] * n)

        if self.dual:
            if self.phase == "open" and verb == "align":
                segment(self.handles, 0.125, -1, 55, 0.34)
                segment(self.handles, -0.003, -1, 40, 0.23)
            elif self.phase == "aligned" and verb == "clamp":
                segment(self.handles, -0.003, 1, 22, 0.34)
            elif self.phase == "closed" and verb in ("raise", "raise_high"):
                height = 0.16 if verb == "raise" else 0.20
                for h in np.linspace(0.002, height, 52):
                    segment(self.handles, h, 1, 1, 0.15)
                segment(self.handles, height, 1, 30, 0.4)
            else:
                raise ValueError("dual phase")
        elif self.phase == "open" and verb == "approach":
            segment(self.src, 0.115, -1, 46)
            segment(self.src, 0.002, -1, 34, 0.25)
        elif self.phase == "aligned" and verb == "grasp":
            segment(self.src, 0.002, 1, 18, 0.16)
        elif self.phase == "closed" and verb == "lift":
            segment(self.src, 0.145, 1, 35, 0.30)
        elif self.phase == "held" and verb in ("stack", "restore", "left", "right"):
            if verb == "stack":
                if self.tracker is None or self.tick - self.last_seen > 16:
                    raise ValueError("stale destination")
                self.base = self.tracker.copy()
                target = self.base
                height = 0.051
            else:
                if verb == "restore":
                    target = self.archive.get(seq)
                    if target is None or np.linalg.norm(target - self.src) > 0.008:
                        raise ValueError("invalid visual evidence")
                else:
                    target = np.array([0.0, 0.17 if verb == "right" else -0.17, 0.82])
                if np.linalg.norm(target[:2] - self.base[:2]) < 0.055:
                    raise ValueError("occupied")
                height = 0.004
            self.waypoint = target
            segment(target, 0.142, 1, 36, 0.36)
            segment(target, height, 1, 32 if verb == "stack" else 55, 0.20)
            segment(target, height, -1, 16, 0.18)
            segment(target, 0.152, -1, 32, 0.35)
            segment(target, 0.152, -1, 20, 0.2)
        else:
            raise ValueError("invalid transition")

    drive = staticmethod(command)

    def tick_once(self, msg):
        if msg.get("hold"):
            self.freeze()
        if msg.get("verb"):
            self.skill(msg["verb"], msg.get("seq"))
        prev = self.xyz()
        if self.queue:
            target, grip, speed = self.queue.popleft()
            if not self.dual and grip < 0 and self.jaw > 0:
                delta = prev[0] - self.waypoint
                height = 0.051 if self.active == "stack" else 0.004
                if (
                    np.linalg.norm(delta[:2]) > 0.015
                    or abs(delta[2] - height) > 0.018
                    or not self.contact
                ):
                    raise ValueError("release guard " + str(delta.round(4)))
                self.phase = "releasing"
            self.jaw = grip
            self.age += 1
            action = self.drive(self.state, target, grip, self.angle, speed)
        else:
            target = self.anchor
            if self.holding and not self.dual:
                target = prev + (self.anchor - prev) * (8 / 18)
            action = self.drive(self.state, target, self.jaw, None, 0.4)
        self.state, *_ = self.env.step(action)
        self.tick += 1
        v = float(np.linalg.norm(self.xyz() - prev, axis=1).max() * 20)
        self.contact = bool(
            self.jaw > 0
            and all(
                abs(self.state[f"robot{i}_gripper_qpos"][0]) > 0.007
                for i in range(2 if self.dual else 1)
            )
        )
        self.stability.append(bool(self.env._check_success()))
        out = {"tick": self.tick, "speed": round(v, 6), "contact": self.contact}
        if self.active and not self.queue:
            verb, self.active = self.active, None
            self.anchor = self.xyz()
            self.phase = {
                "approach": "aligned",
                "align": "aligned",
                "grasp": "closed",
                "clamp": "closed",
                "lift": "held",
            }.get(verb, "done")
            if self.phase in ("closed", "held") and not self.contact:
                raise ValueError("grip")
            out["completed"] = verb

        if (
            self.active in ("stack", "raise", "raise_high")
            and self.age == 6
            and not self.fired
        ):
            self.fired = True
            out["cue"] = True
            if self.case in ("shift", "block", "clear"):
                self.inject()
                out["fixture"] = self.case
        if self.remove == self.tick:
            self.env.sim.data.set_mocap_pos("cover", [0, 0, -1])
            self.env.sim.forward()
            out["removed"] = True
        if self.tick % 2 == 0:
            out.update(self.camera())
            if self.active == "stack" and self.phase == "held":
                if out["blocked"]:
                    out["alert"] = "blocked"
                elif out["seen"] and np.linalg.norm(self.tracker - self.base) > 0.018:
                    out["alert"] = "moved"
                if "alert" in out:
                    self.freeze()
        if not self.dual and self.phase == "held" and not self.contact:
            raise ValueError("lost contact")
        out["phase"] = self.phase
        return out

    def score(self):
        end, _ = reference(self.env, self.dual)
        stable = len(self.stability) == 10 and all(self.stability)
        stats = {
            "fallbacks": self.fallbacks,
            "stable": stable,
            "last_ten": "".join(str(int(v)) for v in self.stability),
            "lift_mm": round(float((end[0, 2] - self.initial[0, 2]) * 1000), 2),
        }
        if not self.dual:
            pos = end[0]
            for k, p in {
                "return": self.initial[0],
                "left": np.array([0.0, -0.17, 0.82]),
                "right": np.array([0.0, 0.17, 0.82]),
            }.items():
                stats[k + "_mm"] = round(float(np.linalg.norm(pos - p) * 1000), 2)
            stats["free_target"] = "right" if self.initial[1, 1] < 0 else "left"
            stats["stack_mm"] = round(
                float(np.linalg.norm(pos[:2] - end[1, :2]) * 1000), 2
            )
        return stats


def send(**fields):
    print(json.dumps(fields, separators=(",", ":")), flush=True)


def main():
    robot = Servo(
        sys.argv[1],
        int(sys.argv[2]),
        sys.argv[3],
        sys.argv[4] == "multi",
        sys.argv[5:] == ["rgbd"],
    )
    try:
        send(tick=0, phase="open", **robot.camera())
        for line in sys.stdin:
            msg = json.loads(line)
            if msg.get("finish"):
                send(**robot.score())
                break
            try:
                out = robot.tick_once(msg)
            except ValueError as exc:
                robot.freeze()
                send(fault=str(exc), tick=robot.tick)
            else:
                send(**out)
    finally:
        if robot.video:
            robot.video.close()
        robot.env.close()


if __name__ == "__main__":
    main()
