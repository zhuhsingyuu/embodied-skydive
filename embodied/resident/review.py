"""Model review uses only images, calibrated object observations and the requested goal."""

import base64

from skydive_agent.types import ScreenFrame

from ..bailian import Bailian
from ..stream.brain import Brain, message

GOALS = ("left", "right", "stack")
ACTIONS = (*GOALS, "repeat", "opposite")


def resolve(action, reference):
    if action in GOALS:
        return action
    if not reference:
        return None
    old = reference["goal"]
    if action == "repeat":
        return old if old in GOALS else None
    if action == "opposite":
        return {"left": "right", "right": "left"}.get(old)
    return None


def frame(state):
    return ScreenFrame(base64.b64decode(state["jpeg"]), 768, 288, seq=state["tick"])


def decision(verdict, goal, zone, opened, blocked, scored):
    # Both the reviewer and the calibrated camera must agree. The independent
    # simulator scorer may veto completion but cannot select a corrective skill.
    if blocked or not opened or zone == "unknown":
        return "ask"
    if verdict == "ACCEPT" and zone == goal and scored:
        return "verified"
    if (
        verdict == "RETRY_" + goal.upper()
        and zone in ("left", "right", "table")
        and zone != goal
        and not scored
    ):
        return "retry"
    return "ask"


class Planner(Brain):
    def __init__(self, backend, limit, reference):
        super().__init__(backend, limit)
        self.reference = reference
        self.correction = False

    def generate(self, prompt, frames, offline):
        if prompt.startswith("You control a simulated Panda"):
            if self.reference:
                ref = self.reference
                frames = [ScreenFrame(ref["jpeg"], 768, 288), *frames]
                prompt += f" Image one is historical evidence for an earlier verified {ref['goal']} placement. The last image is current. Obey the CURRENT task."
            if self.correction:
                prompt += " This is the only repair attempt. Regrasp the red cube at its current position, then complete the original goal."
        return super().generate(prompt, frames, offline)

    async def review(self, goal, start, end):
        zone = end["zone"]
        if not self.remote:
            return "ACCEPT" if zone == goal else "RETRY_" + goal.upper()
        if self.requests >= self.limit:
            raise RuntimeError("request ceiling")
        self.requests += 1
        api = Bailian(client=self.client, max_requests=1)
        prompt = f"""Inspect a simulated Panda placement. The two images are before and after.
Each left panel is the front view. The right panel is wrist view.
Requested goal for RED: {goal}. Stack means red on green, left/right mean the named table pad.
Independent calibrated RGB-D observation of red after release: {zone}.
Gripper open: {end["opened"]}. Obstacle: {end["blocked"]}.
If the requested goal was achieved reply ACCEPT. If misplaced on the table and safe to
regrasp, reply RETRY_LEFT, RETRY_RIGHT or RETRY_STACK for the original goal only.
If occluded or uncertain reply ASK. Output exactly one of these tokens."""
        answer = await api.reflect_low_thinking(
            message(prompt, [frame(start), frame(end)])
        )
        verdict = answer.content.strip()
        return (
            verdict
            if verdict in ("ACCEPT", "RETRY_LEFT", "RETRY_RIGHT", "RETRY_STACK", "ASK")
            else "INVALID"
        )
