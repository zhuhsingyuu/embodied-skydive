"""Two free cubes, one visual plan and two independently scored placements."""

import argparse
import asyncio
import csv
from datetime import datetime
from itertools import product
import json
from pathlib import Path
from xml.etree import ElementTree as ET

import mujoco as mj
import numpy as np
from skydive_agent.context import HistoryStore, SharedKVCacheMemory32K
from skydive_agent.config import AppConfig

from .bailian import Bailian
from .record import Recorder
from .world import Table, PADS

COLORS = ("red", "green")
BODY = {"red": "block", "green": "second"}
PROMPT = """You plan two picks for a MuJoCo gripper. The image is a panorama:
the LEFT PANEL is the overhead camera and the right panel is a side view.
Use only the overhead panel to identify the left and right CUBES near the front.
The pale turquoise pads are destinations, not cubes. One cube is red, one green.
The instruction gives the two destinations. Return one JSON array of two moves
in left-cube-first order. Each move has exactly two fields, "color" (red or green)
and "pad" (A or B). Use each color and each pad once. No markdown or explanation."""


class SortTable(Table):
    @staticmethod
    def scene():
        root = ET.parse(Path(__file__).with_name("table.xml")).getroot()
        world = root.find("worldbody")
        block = ET.SubElement(world, "body", name="second", pos="0 0 .021")
        ET.SubElement(block, "freejoint", name="second_joint")
        ET.SubElement(
            block,
            "geom",
            name="green",
            size=".02 .02 .02",
            mass=".045",
            rgba=".08 .78 .18 1",
        )
        return mj.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))

    def initialize_blocks(self, seed, start):
        rng = np.random.default_rng(seed)
        for color in COLORS:
            side = -1 if start == color else 1
            xy = (0.115 * side, -0.139) + rng.uniform(-0.022, 0.022, 2)
            self.d.joint(BODY[color] + "_joint").qpos[:2] = xy

    def locate(self, color):
        self.tracking = color
        xy = self.sense()[1].block
        if xy is None:
            raise ValueError("lost block")
        return xy


def parse_plan(raw):
    moves = json.loads(raw)
    if not isinstance(moves, list) or len(moves) != 2:
        raise ValueError("expected two moves")
    for m in moves:
        if (
            not isinstance(m, dict)
            or set(m) != {"color", "pad"}
            or m["color"] not in COLORS
            or m["pad"] not in ("A", "B")
        ):
            raise ValueError("invalid move")
    if moves[0]["color"] == moves[1]["color"] or moves[0]["pad"] == moves[1]["pad"]:
        raise ValueError("moves must be a permutation")
    return moves


def rule_for(layout):
    return "BA" if layout == "cross" else "AB"


def rule_plan(t, layout):
    order = sorted(COLORS, key=lambda color: t.locate(color)[0])
    return [dict(color=c, pad=p) for c, p in zip(order, rule_for(layout))]


async def plan(t, hist, model, layout):
    first, last = rule_for(layout)
    cue = f"先将初始画面左边的方块放入 {first} 区，再把右边的方块放入 {last} 区。"
    frame = hist.save_frame(t.frame(1), label="initial")
    memory = SharedKVCacheMemory32K(PROMPT, AppConfig().context)
    memory.append_user("[SORT] " + cue, frame=frame)
    if model is None:
        return rule_plan(t, layout)
    raw = "".join([part async for part in model.stream_fast_action(memory.messages())])
    return parse_plan(raw)


async def execute(t, moves, recorder):
    for move in moves:
        color, pad = move["color"], move["pad"]
        t.locate(color)
        other = next(c for c in COLORS if c != color)
        if np.linalg.norm(np.subtract(t.locate(other), PADS[pad])) < 0.077:
            raise ValueError("second object occupies requested pad")
        t.tracking = color
        if recorder:
            recorder.message = f"Pick {color}   /   Place on {pad}"
        await t.pick()
        await t.place(PADS[pad])
        if t.sense()[1].pad() != pad:
            raise ValueError("visual placement check failed")
    for _ in range(25):
        await t.tick.wait()


async def trial(args, model, out, seed, left, layout):
    hist = HistoryStore(out)
    t = SortTable(seed, left)
    rec = Recorder(t, hist.session_dir, args.backend) if args.record else None
    if rec:
        t.on_step = rec.tick
    clock = None
    status = "done"
    moves = []
    try:
        try:
            moves = await plan(t, hist, model, layout)
            # A single plan is made before motion starts. Exclude API wait from sim time.
            clock = asyncio.create_task(t.clock(False))
            await execute(t, moves, rec)
        except ValueError as ex:
            status = "invalid_plan" if not moves else "execution_error"
            print(status, type(ex).__name__)
            t.hold()
        # Only evaluation knows which cube started on the left.
        other = next(c for c in COLORS if c != left)
        truth = dict(zip((left, other), rule_for(layout)))
        scores = {c: t.score(truth[c], BODY[c]) for c in COLORS}
        order_ok = bool(moves and moves[0]["color"] == left)
        placed = all(x["placed"] for x in scores.values())
        passed = order_ok and placed and status == "done"
        if not passed and status == "done":
            status = "wrong_target_or_order"
        if rec:
            rec.message = "Both blocks placed in order" if passed else "Task incomplete"
            for _ in range(12):
                rec.capture()
        usage = model.last_usage if model else {}
        pin = usage.get("prompt_tokens", 0)
        pout = usage.get("completion_tokens", 0)
        row = dict(
            run=hist.session_dir.name,
            backend=args.backend,
            seed=seed,
            initial_left=left,
            layout=layout,
            plan=" ".join(m["color"] + "-" + m["pad"] for m in moves),
            order_ok=order_ok,
            both_placed=placed,
            passed=passed,
            status=status,
            red_error_mm=scores["red"]["error_mm"],
            green_error_mm=scores["green"]["error_mm"],
            input_tokens=pin,
            output_tokens=pout,
            peak_cny=f"{(pin * 2 + pout * 8) / 1e6:.6f}",
        )
        (hist.session_dir / "result.json").write_text(json.dumps(row, indent=2))
        return row
    finally:
        if clock is not None:
            clock.cancel()
            await asyncio.gather(clock, return_exceptions=True)
        if rec:
            rec.close()
        t.close()


async def main(args):
    cases = (
        list(product((7, 19, 41), COLORS, ("parallel", "cross")))
        if args.matrix
        else [(args.seed, args.left, args.layout)]
    )
    model = Bailian(max_requests=len(cases)) if args.backend == "bailian" else None
    out = Path("runs") / datetime.now().strftime("sort-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    passed = 0
    try:
        with (out / "results.csv").open("x") as f:
            for i, case in enumerate(cases):
                row = await asyncio.wait_for(
                    trial(args, model, out, *case), timeout=120
                )
                if i == 0:
                    writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
                passed += int(row["passed"])
                print(case, row["plan"], row["status"], flush=True)
    finally:
        if model:
            await model.aclose()
    print("Passed", passed, "of", len(cases))
    return int(passed != len(cases))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend", choices=("bailian", "local"), default="local")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--left", choices=COLORS, default="red")
    p.add_argument("--layout", choices=("parallel", "cross"), default="cross")
    p.add_argument(
        "--matrix",
        action="store_true",
        help="12 cases, 1 request each if using Bailian",
    )
    p.add_argument("--record", action="store_true")
    raise SystemExit(asyncio.run(main(p.parse_args())))
