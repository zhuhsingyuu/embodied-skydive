"""Identical robot grammar for an offline wiring check and a DeepSeek visual policy."""

from __future__ import annotations

import json
import os

from skydive_agent.actions.parser import parse_action_line
from skydive_agent.config import LLMConfig
from skydive_agent.llm import LLMCallResult, UnifiedDualModeLLM

SYSTEM = """You operate a simulated gripper. Each message includes the latest instruction,
proprioception, and an RGB image pair (left top view, right oblique). A and B are side
pads, C is the back pad. A blue book covering a pad blocks it. The red cube is the only payload.
If attached, a SECOND image pair is a retrieved past observation, never the current scene.
The latest instruction supersedes earlier targets. Only use history for a return.
For [ACT] reply with one JSON object, no markdown. Choose from
{"verb":"pick"}, {"verb":"place","pad":"A"} (A/B/C), {"verb":"ask"}, {"verb":"done"}.
Pick only with empty fingers. Place only if holding and destination is clear.
An explicit destination A, B or C does not require a recorded origin.
Only when the instruction asks for 原位 (original position), use any provided history.
A non-null remembered_origin identifies the original pad. If the field is absent, read
the red cube's location in the SECOND image pair of this message. Look at the left
panel of that past pair: pad A is left, B is right. The unlabeled center circle is
not the origin. If no history is provided or no origin can be established, ask.
A blue book in the CURRENT scene overrides a free pad in a past observation.
If that requested origin is unknown, or the requested pad appears in blocked, ask.
When holding is true, visible_pad is null because the cube is in the fingers.
An empty blocked list means all pads are free. A valid clear destination and
a held cube call for place. The field previous reports prior progress, not a new instruction.
For [CHECK] use the NEW observation and last result. Return JSON with booleans
task_completed, should_continue, and a string next_action_plan. A held item is not placed.
Never generate code, desktop actions, or multiple commands."""


# The fast-only loop never receives CHECK requests. Give it just one output grammar.
ACTION_ONLY = (
    SYSTEM.split("For [CHECK]")[0]
    + """
If holding is false after executing a place, and visible_pad is the destination,
reply with exactly {"verb":"done"}. No other fields are allowed.
If the target is in the blocked list, reply with exactly {"verb":"ask"}.
Use only the four allowed actions. Do not explain, plan, or return a report."""
)


def parse_robot_action(raw):
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("expected a JSON object")
    verb = obj.get("verb")
    if verb == "place":
        if set(obj) != {"verb", "pad"} or obj["pad"] not in ("A", "B", "C"):
            raise ValueError("invalid destination")
    elif verb not in ("pick", "ask", "done") or len(obj) != 1:
        raise ValueError("unrecognized action")
    command = parse_action_line(json.dumps(obj))
    if command is None:
        raise ValueError("cannot parse action")
    return command


class DeepSeek(UnifiedDualModeLLM):
    """Keep the upstream SSE and reflection transports, adapt official API parameters."""

    def __init__(self, *, client=None, key=None, max_requests=None):
        key = key or os.environ.get("DEEPSEEK_API_KEY")
        if not key:
            raise ValueError(
                "DEEPSEEK_API_KEY missing. Use --backend local to test offline."
            )
        cfg = LLMConfig(
            base_url="https://api.deepseek.com",
            model="deepseek-flash",
            api_key_value=key,
            action_max_tokens=128,
            reflect_max_tokens=1024,
            timeout_s=30,
        )
        super().__init__(cfg, http_client=client)
        self.max_requests = max_requests
        self.requests = 0
        self._client.event_hooks["request"].append(self.guard_request)
        self._dedup_checked = True  # No local image-cache proxy on this endpoint.

    async def guard_request(self, request):
        if (
            request.method != "POST"
            or str(request.url) != "https://api.deepseek.com/chat/completions"
        ):
            raise ValueError("unexpected API endpoint")
        if self.max_requests is not None and self.requests >= self.max_requests:
            raise RuntimeError("API request budget exhausted")
        self.requests += 1

    def build_fast_action_payload(self, messages):
        payload = super().build_fast_action_payload(messages)
        payload.pop("chat_template_kwargs")
        payload.update(
            thinking={"type": "disabled"}, response_format={"type": "json_object"}
        )
        return payload

    def build_low_reflect_payload(self, messages):
        payload = super().build_low_reflect_payload(messages)
        payload.pop("chat_template_kwargs")
        payload.pop("temperature")
        payload.update(thinking={"type": "enabled"}, reasoning_effort="low")
        return payload


class LocalPolicy:
    """Deterministic test double. Consumes only the same public observation packet."""

    last_usage = {}
    last_ttft_ms = None

    @staticmethod
    def action(messages):
        packet = json.loads(messages[-1]["content"][0]["text"].split(" ", 1)[1])
        goal = packet["instruction"]
        pad = (
            packet.get("remembered_origin")
            if "原位" in goal
            else next((p for p in "ABC" if p in goal), None)
        )
        if not pad or pad in packet["blocked"]:
            return {"verb": "ask"}
        if packet["holding"]:
            return {"verb": "place", "pad": pad}
        if packet["visible_pad"] == pad:
            return {"verb": "done"}
        return {"verb": "pick"}

    async def stream_fast_action(self, messages):
        yield json.dumps(self.action(messages))

    async def reflect_low_thinking(self, messages):
        complete = self.action(messages)["verb"] == "done"
        return LLMCallResult(
            content=json.dumps(
                dict(
                    task_completed=complete,
                    should_continue=not complete,
                    next_action_plan="",
                )
            )
        )

    async def aclose(self):
        pass
