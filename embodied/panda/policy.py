"""Skill protocol. Only complete, valid records can reach the servo."""

import io
import json
from collections import deque

import numpy as np
from PIL import Image, ImageDraw
from skydive_agent.types import ScreenFrame

from ..stream.brain import contact_sheet
from ..stream.protocol import unique_fields


def choices(goal, phase):
    if goal == "return" and phase == "held":
        return [{"recall"}]
    if goal in ("dual", "dual_high") and phase == "open":
        return [{"align"}, {"clamp"}, {"raise" if goal == "dual" else "raise_high"}]
    if goal not in ("stack", "restore", "left", "right", "free"):
        raise ValueError("invalid goal")
    if phase not in ("open", "held"):
        raise ValueError("unsafe restart phase")
    prefix = [{"approach"}, {"grasp"}, {"lift"}] if phase == "open" else []
    return prefix + [{"left", "right"} if goal == "free" else {goal}]


class Plan:
    def __init__(self, goal, phase, number, epoch, frames, index=None):
        self.goal = goal
        self.phase = phase
        self.number = number
        self.epoch = epoch
        self.frames = frames
        self.index = index or {}
        self.pending = deque()
        self.steps = choices(goal, phase)
        self.buffer = ""
        self.done = False
        self.failed = False
        self.chosen = None
        self.green_side = None

    def feed(self, part, final=False):
        self.buffer += part
        if final:
            self.buffer += "\n"
        while "\n" in self.buffer:
            raw, self.buffer = self.buffer.split("\n", 1)
            if not raw.strip():
                continue
            if len(raw) > 120 or not self.steps:
                raise ValueError("excess command")
            item = json.loads(raw, object_pairs_hook=unique_fields)
            if not isinstance(item, dict) or not isinstance(item.get("skill"), str):
                raise ValueError("skill object required")  # noqa: TRY004 - invalid message
            skill = item["skill"]
            options = self.steps.pop(0)
            if skill == "recall":
                seq = item.get("seq")
                if type(seq) is not int or seq not in self.index or len(item) != 2:
                    raise ValueError("bad archive key")
                self.chosen = seq
            elif len(item) != 1:
                raise ValueError("unknown fields")
            if skill == "ask":
                self.steps.clear()
            elif skill not in options:
                raise ValueError("out of order or conflicting goal")
            self.pending.append(skill)
        if len(self.buffer) > 120 or (final and self.steps):
            raise ValueError("incomplete plan")
        self.done = final


PROMPT = """You control a simulated Panda robot. Reply ONLY with one JSON object per line,
each with just one key, skill. Example format: {"skill":"approach"}.
No lists, explanations, or markdown. Newest view is last. Left panel: front camera.
Right: wrist or side camera. Avoid unsafe placements. If uncertain return only {"skill":"ask"}.
One arm: approach means line up over red and lower, grasp closes the fingers,
lift raises the red cube. stack places it on the green cube. left and right place it
on the corresponding table side. Output all necessary skills in order, ending at the requested destination.
Two arms: align both with opposite handles, clamp both, then raise (normal) or raise_high (extra high).
"""


def decide(brain, p):
    frames = p.frames
    if p.goal == "return":
        task = """Select a frame showing the red block resting on the table at its ORIGINAL
location before it was picked up. Call the tool exactly once with {"skill":"recall","seq":N}
where N is the numeric label from the contact sheet. Available frames: """ + str(
            list(p.index)
        )
        frames = [contact_sheet(p.index)]
    elif p.goal == "restore":
        task = """Already holding the red block. Last image is a PAST frame selected by you.
If it shows that block at its original resting position, output only {"skill":"restore"} to put it back there."""
    elif p.goal.startswith("dual"):
        task = (
            "Coordinate two arms to lift the pot at "
            + ("extra high" if p.goal == "dual_high" else "normal")
            + " height."
        )
    else:
        goal = {
            "stack": "stack red on green",
            "left": "place red on the left",
            "right": "place red on the right",
            "free": "put red on the opposite side of the table from green. When the green cube lies on the RIGHT half, choose left. When green is on the LEFT half, choose right",
        }[p.goal]
        task = (
            (
                "Red is already held and lifted. Only emit destination. "
                if p.phase == "held"
                else "Single arm, empty jaws. "
            )
            + "Task: "
            + goal
        )

    def offline():
        if p.index:
            for seq, frame in p.index.items():
                with Image.open(io.BytesIO(frame.jpeg_bytes)) as view:
                    if np.asarray(view).max() > 30:
                        return [{"skill": "recall", "seq": seq}]
            return [{"skill": "ask"}]
        if p.green_side:
            return [{"skill": "right" if p.green_side == "left" else "left"}]
        steps = choices(p.goal, p.phase)
        if p.goal == "free":
            with Image.open(io.BytesIO(p.frames[-1].jpeg_bytes)) as image:
                r, g, b = np.asarray(image, dtype=float)[:, :384].transpose(2, 0, 1)
            _, x = np.where((g > 1.35 * r) & (g > 1.35 * b) & (g > 30))
            if not len(x):
                return [{"skill": "ask"}]
            steps[-1] = {"right" if np.median(x) < 192 else "left"}
        return [{"skill": next(iter(options))} for options in steps]

    if p.green_side:
        task += f" Your last proposal conflicts with the calibrated camera. It shows GREEN on the {p.green_side.upper()} side. Reply with just one destination skill for RED, on the OPPOSITE side."
    if p.goal == "free":
        with Image.open(io.BytesIO(p.frames[-1].jpeg_bytes)) as im:
            camera = im.crop((0, 0, 384, 288)).resize((768, 576))
        draw = ImageDraw.Draw(camera)
        for y in range(0, 576, 16):
            draw.line((384, y, 384, y + 8), fill="white", width=2)
        draw.text((125, 20), "LEFT", fill="white", font_size=24)
        draw.text((570, 20), "RIGHT", fill="white", font_size=24)
        data = io.BytesIO()
        camera.save(data, "JPEG", quality=92)
        frames = [ScreenFrame(data.getvalue(), 768, 576)]
        task += " One front view only. Use the vertical dashed white line as the center. Read the GREEN cube, not red."
    if p.goal == "return":
        prompt = (
            "Select visual evidence. Reply with one JSON call and no other text. "
            + task
        )
    elif p.goal == "restore":
        prompt = (
            "Respond in JSON without markdown. First image current, second image historical. "
            + task
        )
    else:
        valid = (
            {"align", "clamp", "raise", "raise_high"}
            if p.goal.startswith("dual")
            else {"approach", "grasp", "lift", "stack", "left", "right"}
        )
        if p.phase == "held":
            valid = {"stack", "left", "right"}
        prompt = (
            PROMPT
            + task
            + "\nAllowed skill names exactly: "
            + str(sorted(valid))
            + ". Emit "
            + str(len(p.steps))
            + " JSON line(s), one skill per line. No arguments. Both arms use ONE shared command per stage. For example, "
            + (
                '{"skill":"align"}'
                if p.goal.startswith("dual")
                else '{"skill":"stack"}'
            )
            + "."
        )
    return brain.generate(prompt, frames, offline)
