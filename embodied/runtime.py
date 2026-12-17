"""Native MiniSkydive session: robot observations, bounded skills and replanning."""

from __future__ import annotations

import asyncio
import io
import json
import time

import numpy as np
from PIL import Image
from skydive_agent.agent import SkyDiveRuntime, parse_reflection_json
from skydive_agent.config import AppConfig
from skydive_agent.context import SharedKVCacheMemory32K
from skydive_agent.types import ActionResult

from .policy import ACTION_ONLY, SYSTEM, parse_robot_action
from .world import PADS


class RobotExecutor:
    def __init__(self, table):
        self.table = table
        self.epoch = 0

    def cancel(self):
        self.epoch += 1
        self.table.hold()

    async def execute(self, cmd, frame):
        start = time.monotonic()
        epoch = self.epoch
        try:
            if cmd.verb == "pick":
                await self.table.pick()
            elif cmd.verb == "place":
                pad = cmd.args["pad"]
                if pad not in PADS or pad in self.table.sense()[1].blocked:
                    raise ValueError("destination occupied or invalid")
                await self.table.place(PADS[pad])
            elif cmd.verb not in ("ask", "done"):
                raise ValueError("forbidden verb")
            if epoch != self.epoch:
                raise ValueError("superseded")
        except (KeyError, ValueError) as exc:
            self.table.hold()
            return ActionResult(cmd, ok=False, error=str(exc), simulated=True)
        except asyncio.CancelledError:
            self.table.hold()
            raise
        return ActionResult(
            cmd, elapsed_ms=(time.monotonic() - start) * 1000, simulated=True
        )


def read_origin(frame, table):
    """Recognize the red block on the archived RGB image, without the scene seed."""
    top = np.asarray(Image.open(io.BytesIO(frame.jpeg_bytes)), dtype=np.int16)
    found = []
    for pad in ("A", "B"):
        x, y = table.project(PADS[pad])
        patch = top[y - 20 : y + 20, x - 20 : x + 20]
        if ((patch[:, :, 0] > 100) & (patch[:, :, 0] > 2 * patch[:, :, 1])).sum() > 140:
            found.append(pad)
    return found[0] if len(found) == 1 else None


class NativeSession(SkyDiveRuntime):
    """Keep upstream input arbitration, frame provider, history, context and model transport.
    Replace the desktop-only task loop and its prompt. Only JSON robot verbs reach the executor.
    """

    def __init__(
        self,
        table,
        policy,
        history,
        recall_mode,
        log,
        reflect=True,
        *,
        evidence="both",
        recover=False,
    ):
        cfg = AppConfig()
        cfg.agent.auto_capture_screen = False
        cfg.agent.allow_slow_bash = False
        cfg.agent.early_action_on_partial = False
        cfg.agent.dry_run = False
        cfg.asr.mode = "mock"
        cfg.vad.backend = "energy"
        super().__init__(
            cfg,
            llm=policy,
            executor=RobotExecutor(table),
            history=history,
            frame_provider=table.frame,
        )
        self.memory = SharedKVCacheMemory32K(
            SYSTEM if reflect else ACTION_ONLY, cfg.context
        )
        self.table = table
        self.recall_mode = recall_mode
        if evidence not in {"state", "image", "both"}:
            raise ValueError("unknown evidence type")
        self.evidence = evidence
        self.recover = recover
        self.denied = None
        self.log = log
        self.reflect = reflect
        self.step = 0
        self.origin = None
        self.archive = None
        self.anchors = {}

    def remember(self, label):
        self.anchors[label] = self.capture_now(label).seq

    def recall(self):
        if self.recall_mode == "off":
            return
        key = "origin" if self.recall_mode == "real" else "staged"
        seq = self.anchors.get(key)
        if seq is None:
            return
        result = self.history.recall_window(
            range_kind="seq", range_start=seq, range_end=seq
        )
        self.history.log_recall(result)
        self.archive = next((f for f in result.frames if f.seq == seq), None)
        if self.archive:
            self.origin = read_origin(self.archive, self.table)
        self.log("recall", source=key, seq=seq, origin=self.origin)

    def observe(self, goal, mode, note):
        current = self.capture_now(mode)
        view = self.table.last_view
        obj = dict(
            instruction=goal,
            holding=view.held(),
            blocked=sorted(view.blocked),
            visible_pad=view.pad() if not view.held() else None,
            tool_xyz_m=[round(x, 4) for x in view.tool],
            jaw_gap_mm=round(view.fingers * 1000, 1),
            previous=note,
        )
        if "原位" in goal and self.evidence != "image" and self.recall_mode != "off":
            obj["remembered_origin"] = self.origin
        self.memory.append_user(
            f"[{mode}] " + json.dumps(obj, ensure_ascii=False),
            frame=current,
            extra_frames=[self.archive]
            if self.archive and self.evidence != "state"
            else [],
        )
        return current

    async def stop_current(self, reason="user_stop"):
        if self._active_task and not self._active_task.done():
            self.executor.cancel()
            self.log("cancel", reason=reason, epoch=self.executor.epoch)
        await super().stop_current(reason)

    async def _run_goal(self, goal, *, source, **kwargs):
        self.log("goal", instruction=goal, source=source)
        self.origin = self.archive = None
        if "原位" in goal:
            self.recall()
        epoch = self.executor.epoch
        note = ""
        clarification_only = False
        try:
            for _ in range(4):
                self.step += 1
                frame = self.observe(goal, "ACT", note)
                raw = ""
                started = time.monotonic()
                async for delta in self.llm.stream_fast_action(self.memory.messages()):
                    raw += delta
                    if len(raw) > 512:
                        raise ValueError("oversize command")
                try:
                    cmd = parse_robot_action(raw)
                except ValueError:
                    self.table.hold()
                    self.log("invalid_action", usage=self.llm.last_usage)
                    return "invalid_action"
                if epoch != self.executor.epoch:
                    return "cancelled"
                self.log(
                    "action",
                    step=self.step,
                    command=cmd.raw,
                    seq=frame.seq,
                    ms=round(1000 * (time.monotonic() - started)),
                    usage=self.llm.last_usage,
                )
                self.memory.append_assistant(raw)
                if clarification_only and cmd.verb != "ask":
                    self.table.hold()
                    self.log("guard", reason="movement locked after refusal")
                    return "rejected"
                if (
                    cmd.verb == "place"
                    and "原位" in goal
                    and cmd.args["pad"] != self.origin
                ):
                    self.log("guard", reason="unknown or conflicting origin")
                    return "rejected"
                result = await self.executor.execute(cmd, frame)
                self.history.log_actions(
                    self.step, raw, [result], ttft_ms=self.llm.last_ttft_ms
                )
                self.log("result", ok=result.ok, error=result.error)
                if not result.ok:
                    if (
                        cmd.verb == "place"
                        and result.error == "destination occupied or invalid"
                    ):
                        self.denied = cmd.args["pad"]
                        if (
                            self.recover
                            and not clarification_only
                            and self.table.sense()[1].held()
                        ):
                            clarification_only = True
                            note = f"Placement on {self.denied} refused before motion. The destination is occupied. Still holding. No movement permitted."
                            self.log("feedback", pad=self.denied)
                            continue
                    return "rejected"
                if cmd.verb == "ask":
                    return "ask"
                if cmd.verb == "done":
                    return "done"
                note = cmd.raw + " executed"
                if self.reflect:
                    self.observe(goal, "CHECK", note)
                    report = await self.llm.reflect_low_thinking(self.memory.messages())
                    try:
                        verdict = parse_reflection_json(report.content)
                    except ValueError:
                        self.table.hold()
                        self.log("invalid_check", usage=report.usage)
                        return "invalid_check"
                    self.memory.append_assistant(report.content)
                    self.log(
                        "check", completed=verdict.task_completed, usage=report.usage
                    )
                    if verdict.task_completed:
                        return "done"
                    if not verdict.should_continue:
                        return "stopped"
                    note = verdict.next_action_plan
            return "step_limit"
        finally:
            self._state = "idle"
            self._current_goal = None

    async def start_goal(self, goal, source):
        await self.submit_text(goal, source=source, wait=False)
        return self._active_task
