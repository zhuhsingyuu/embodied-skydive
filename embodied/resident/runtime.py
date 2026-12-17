"""One active Panda at a time, with one in-scene corrective attempt."""

import asyncio
import os
import time

from ..panda.__main__ import parse
from ..panda.session import Bridge, Session
from .review import Planner, decision, frame, resolve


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
        for i in range(2):
            if self.cancel:
                return "stopped", None
            start = await self.bridge.step(prepare=True, fault=fault and not i)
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
            end = await self.bridge.step(inspect=True)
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
        return "retry_limit", None

    async def run(self, action, tag=None, save=None, seed=None, fault=False):
        if self.busy:
            return {"status": "busy"}
        if self.reset_required and seed is None:
            return {"status": "needs_reset"}
        if fault and not self.options.diagnostics:
            return {"status": "diagnostics_disabled"}
        ref = self.memory.recall(tag) if action in ("repeat", "opposite") else None
        goal = resolve(action, ref)
        if goal is None:
            return {"status": "no_reference"}
        self.busy = True
        self.cancel = False
        start = time.monotonic()
        try:
            source = ref["id"] if ref else None
            key = self.memory.begin(action, goal, save, source)
            row = {
                "id": key,
                "action": action,
                "goal": goal,
                "reference": source,
                "backend": self.options.backend,
                "fault": fault,
                "attempts": [],
            }
            brain = Planner(self.options.backend, self.options.max_requests, ref)
            photo = None
            try:
                result, photo = await asyncio.wait_for(
                    self.execute(brain, goal, seed, fault, row), self.options.timeout
                )
            except TimeoutError:
                result = "timeout"
            except Exception as exc:  # noqa: BLE001 - isolate tasks and never forward transport secrets
                row["error"] = type(exc).__name__
                result = "error"
            finally:
                await brain.close()
            if self.cancel:
                result, photo = "stopped", None
            if result != "verified":
                # A timed-out/held/uncertain scene is never silently resumed.
                self.reset_required = True
                await self.close()
            row.update(
                status=result,
                requests=brain.requests,
                elapsed_s=round(time.monotonic() - start, 3),
            )
            self.memory.finish(key, row, photo)
            self.count += 1
            return row
        finally:
            self.busy = False
            self.active = None
