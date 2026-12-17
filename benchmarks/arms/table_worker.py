"""Single Panda scene retained across commands. Only local simulation I/O."""

import json
import sys

import numpy as np
from control import command, grasp_axis
from robosuite.utils.transform_utils import quat2mat
from targets import clouds, cube
from worker import Servo, send

PADS = {"left": np.array([0.0, -0.17, 0.82]), "right": np.array([0.0, 0.17, 0.82])}


class Table(Servo):
    def __init__(self, seed):
        super().__init__("stack", seed, None)
        self.misplace = False

    @staticmethod
    def drive(state, target, grip, angle, speed):
        # Keep the tool axis vertical across repeated pick-and-place cycles.
        # OSC accepts incremental rotations in world coordinates.
        action = command(state, target, grip, angle, speed)
        axis = quat2mat(state["robot0_eef_quat"])[:, 2]
        tilt = np.cross(axis, [0.0, 0.0, -1.0])
        action[3:5] = np.clip(2 * tilt[:2], -0.15, 0.15)
        return action

    def skill(self, verb, seq=None):
        if self.misplace and verb in (*PADS, "stack"):
            # Test fixture: change only the requested destination. The servo still
            # has to carry and release the cube with all ordinary guards enabled.
            verb = (
                ("left" if verb == "right" else "right")
                if self.misplace is True
                else self.misplace
            )
            self.misplace = False
        super().skill(verb, seq)
        if verb in (*PADS, "stack"):
            # Square the block while in transit to avoid cumulative wrist rotation.
            self.angle = 0.0
            # A crossing from pad to pad is twice as long as the original
            # central pick. Keep the cube high until lateral motion settles.
            if np.linalg.norm(self.waypoint[:2] - self.src[:2]) > 0.14:
                self.queue.extendleft([self.queue[0]] * 62)
            # Clear both overhead sight lines before the final observation.
            self.queue.extend([(np.array([[-0.18, 0, 1.04]]), -1, 0.38)] * 42)

    def locate(self):
        for name in ("birdview", "agentview", "sideview"):
            parts = clouds(self.env.sim, camera=name)
            try:
                src, yaw = cube(parts, "red")
                base, _ = cube(parts, "green")
            except ValueError:
                continue
            if min(np.linalg.norm(src[:2] - p[:2]) for p in PADS.values()) < 0.02:
                zone = min(PADS, key=lambda k: np.linalg.norm(PADS[k] - src))
            else:
                zone = "table"
            return zone, src, base, yaw
        # A stacked red cube has a top face at 890 mm; the green one is partly hidden.
        p = clouds(self.env.sim)["red"]
        top = p[np.abs(p[:, 2] - 0.89) < 0.002, :2]
        if (
            len(top) > 40
            and np.linalg.norm(np.median(top, axis=0) - self.base[:2]) < 0.02
        ):
            return "stack", None, None, None
        return "unknown", None, None, None

    def prepare(self, fault):
        if self.active or self.contact or self.phase not in ("open", "done"):
            raise ValueError("reset required")
        zone, self.src, base, angle = self.locate()
        if self.src is None:
            raise ValueError("red is not accessible on table")
        self.base = self.tracker = base
        self.angle = grasp_axis(self.src, base, angle, adapt=zone not in PADS)
        self.last_seen = self.tick
        self.archive.clear()
        self.stability.clear()
        self.misplace = fault
        self.fired = False
        self.phase = "open"
        return dict(tick=self.tick, zone=zone, **self.camera())

    def inspect(self):
        zone, *_ = self.locate()
        score = self.score()
        # Never pass these independent simulator measurements into model prompts.
        return dict(
            tick=self.tick,
            zone=zone,
            opened=self.jaw < 0,
            scores={
                "left": score["left_mm"] < 20,
                "right": score["right_mm"] < 20,
                "stack": score["stable"],
            },
            **self.camera(),
        )


def main():
    robot = Table(int(sys.argv[2]))
    try:
        send(ready=True)
        for line in sys.stdin:
            msg = json.loads(line)
            try:
                if msg.get("prepare"):
                    fault = msg.get("fault", False)
                    if type(fault) is not bool and fault not in PADS:
                        raise ValueError("invalid fixture")
                    out = robot.prepare(fault)
                elif msg.get("inspect"):
                    if msg.get("drop"):
                        out = {
                            "missing": True,
                            "opened": robot.jaw < 0,
                            "idle": not robot.active,
                            "tick": robot.tick,
                        }
                    else:
                        out = robot.inspect()
                else:
                    out = robot.tick_once(msg)
            except ValueError as exc:
                robot.freeze()
                out = {"fault": str(exc), "tick": robot.tick}
            send(**out)
    finally:
        robot.env.close()


if __name__ == "__main__":
    main()
