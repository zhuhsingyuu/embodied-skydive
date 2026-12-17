"""One active Panda at a time, with bounded observation and in-scene recovery."""

import asyncio
import os
import time

from ..panda.__main__ import parse
from ..panda.session import Bridge, Session
from .review import Planner, decision, frame, resolve
from .semantic import describe, select


class TableBridge(Bridge):
    script = "benchmarks/arms/table_worker.py"


class Resident:
    def __init__(self, options, memory):
        self.options = options
        self.memory = memory
        self.started = time.monotonic()
        self.bridge = None
        self.scene = 0
        self.active = None
        self.busy = False
        self.cancel = False
        self.reset_required = False
        self.count = 0

    def status(self):
        child = getattr(self.bridge, "child", None)
        return {
            "status": "busy" if self.busy else "idle",
            "pid": os.getpid(),
            "worker": child.pid if child and child.returncode is None else None,
            "scene": self.scene,
            "requires_reset": self.reset_required,
            "backend": self.options.backend,
            "uptime_s": round(time.monotonic() - self.started, 2),
            "tasks": self.count,
            "retained": self.memory.size(),
        }

    def stop(self):
        if self.busy:
            self.cancel = True
            if self.active and not self.active.end.is_set():
                self.active.redirect("stop", "resident")
        return {"status": "stopping" if self.busy else "idle"}

    async def close(self):
        if self.bridge:
            await self.bridge.close()
            self.bridge = None

    async def attempt(self, brain, start, goal, args, record):
        args.case = goal
        task = Session(args, brain)
        task.goal = goal
        self.active = task
        task.tick = start["tick"]
        try:
            await task.run(self.bridge, start, None)
        finally:
            self.active = None
            task.end.set()
            record["skills"] = [e["skill"] for e in task.events if e["event"] == "act"]
            record["completed"] = [
                e["skill"] for e in task.events if e["event"] == "completed"
            ]
            for event in task.events:
                if event["event"] == "guard":
                    record["guard"] = event["reason"]
            record["execution"] = task.status
            record["end_tick"] = task.tick
            await asyncio.gather(*list(task.jobs), return_exceptions=True)
        return task.status

    async def execute(self, brain, goal, seed, fault, row):
        args = parse(
            [
                "--seed",
                str(seed if seed is not None else 320),
                "--backend",
                self.options.backend,
                "--watch-hz",
                "0",
            ]
            + (["--fast"] if self.options.fast else [])
        )
        if seed is not None or self.bridge is None:
            await self.close()
            self.bridge = TableBridge()
            await self.bridge.start(args)
            self.scene += 1
            self.reset_required = False
        row["scene"] = self.scene
        row["worker"] = self.bridge.child.pid
        challenge = row.get("challenge")
        repairs = getattr(self.options, "repairs", 1)
        rescanned = False
        for i in range(repairs + 1):
            if self.cancel:
                return "stopped", None
            fixture = fault and not i
            if challenge == "cascade":
                fixture = ("right", "left", False)[i]
            elif challenge == "repeat":
                fixture = True
            start = await self.bridge.step(prepare=True, fault=fixture)
            if "fault" in start:
                return "needs_reset", None
            attempt = {"start_tick": start["tick"], "before": start["zone"]}
            row["attempts"].append(attempt)
            if self.cancel:
                return "stopped", None
            if start["zone"] != goal:
                brain.correction = i > 0
                status = await self.attempt(brain, start, goal, args, attempt)
                if status != "done":
                    return status, None
            else:
                attempt.update(
                    skills=[],
                    completed=[],
                    execution="already_there",
                    end_tick=start["tick"],
                )
            if self.cancel:
                return "stopped", None
            drop = challenge == "blind" or (
                i == 0 and challenge in ("dropout", "cascade")
            )
            end = await self.bridge.step(inspect=True, drop=drop)
            if self.cancel:
                return "stopped", None
            if end.get("missing"):
                if rescanned or not end.get("opened") or not end.get("idle"):
                    return "ask", None
                rescan = await brain.missing_view(goal)
                attempt["perception"] = {
                    "issue": "missing",
                    "decision": rescan,
                    "tick": end["tick"],
                }
                if self.cancel:
                    return "stopped", None
                if rescan != "RESCAN":
                    return "ask", None
                rescanned = True
                end = await self.bridge.step(inspect=True, drop=challenge == "blind")
                if end.get("missing") or end.get("tick") != attempt["end_tick"]:
                    attempt["perception"]["result"] = "unavailable"
                    return "ask", None
                attempt["perception"]["result"] = "recovered"
            if "fault" in end:
                return "rejected", None
            if self.cancel:
                return "stopped", None
            verdict = await brain.review(goal, start, end)
            if self.cancel:
                return "stopped", None
            scored = end["scores"][goal]
            choice = decision(
                verdict, goal, end["zone"], end["opened"], end["blocked"], scored
            )
            attempt.update(
                after=end["zone"], review=verdict, decision=choice, score=scored
            )
            if choice == "verified":
                self.reset_required = goal == "stack"
                return "verified", frame(end).jpeg_bytes
            if choice != "retry":
                return "ask", None
            if i >= repairs:
                attempt["decision"] = "retry_limit"
                break
            if end["zone"] in brain.outcomes:
                attempt["decision"] = "no_progress"
                return "no_progress", None
            brain.outcomes.append(end["zone"])
        return "retry_limit", None

    async def run(
        self,
        action,
        tag=None,
        save=None,
        seed=None,
        fault=False,
        challenge=None,
        text=None,
        preview=False,
    ):
        if self.busy:
            return {"status": "busy"}
        if self.reset_required and seed is None and not preview:
            return {"status": "needs_reset"}
        if (fault or challenge) and not self.options.diagnostics:
            return {"status": "diagnostics_disabled"}
        if action == "language" and self.options.backend != "bailian":
            return {"status": "model_required"}
        ref = self.memory.recall(tag) if action in ("repeat", "opposite") else None
        if action != "language" and resolve(action, ref) is None:
            return {"status": "no_reference"}
        brain = Planner(self.options.backend, self.options.max_requests, ref)
        self.busy = True
        self.cancel = False
        start = time.monotonic()
        key = None
        row = {
            "action": action,
            "backend": self.options.backend,
            "fault": fault,
            "attempts": [],
        }
        photo = None
        result = "interrupted"
        try:
            async with asyncio.timeout(self.options.timeout):
                op = action
                if action == "language":
                    summaries = describe(self.memory.candidates())
                    choice = await select(brain, text, summaries, lambda: self.cancel)
                    if self.cancel or not choice:
                        return {
                            "status": "stopped" if self.cancel else "ask",
                            "requests": brain.requests,
                        }
                    op = choice.op
                    ref = self.memory.by_id(choice.source) if choice.source else None
                    brain.reference = ref
                    row.update(text=text, operation=op, candidates=len(summaries))
                goal = resolve(op, ref)
                if goal is None:
                    return {"status": "ask", "requests": brain.requests}
                source = ref["id"] if ref else None
                row.update(goal=goal, reference=source)
                if preview:
                    return dict(row, status="preview", requests=brain.requests)
                if challenge == "cascade" and goal != "stack":
                    return {"status": "invalid", "requests": brain.requests}
                if challenge:
                    row["challenge"] = challenge
                key = self.memory.begin(action, goal, save, source)
                row["id"] = key
                result, photo = await self.execute(brain, goal, seed, fault, row)
        except TimeoutError:
            result = "timeout"
        except Exception as exc:  # noqa: BLE001 - isolate each task and avoid disclosing transport secrets
            row["error"] = type(exc).__name__
            result = "error"
        finally:
            try:
                await brain.close()
                if key is not None:
                    if self.cancel:
                        result, photo = "stopped", None
                    if result != "verified":
                        self.reset_required = True
                        await self.close()
                    row.update(
                        status=result,
                        requests=brain.requests,
                        elapsed_s=round(time.monotonic() - start, 3),
                    )
                    self.memory.finish(key, row, photo)
                    self.count += 1
            finally:
                self.busy = False
                self.active = None
        if key is None:
            row.update(status=result, requests=brain.requests)
        return row
