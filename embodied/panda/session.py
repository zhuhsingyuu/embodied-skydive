"""Asynchronous model streams and input arbitration with a separate servo process."""

import asyncio
import base64
import json
import os
import time
from collections import deque
from pathlib import Path

from skydive_agent.types import ScreenFrame

from ..stream.brain import Brain
from ..stream.speech import Recognizer, keyboard, listen
from .policy import Plan, decide


class Bridge:
    script = "benchmarks/arms/worker.py"

    async def start(self, args):
        binary = Path(".deps/arms/bin/python")
        if not binary.exists():
            raise FileNotFoundError("run ./benchmarks/arms/setup.sh")
        # The simulator receives no cloud credentials.
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            in (
                "PATH",
                "HOME",
                "LD_LIBRARY_PATH",
                "MUJOCO_GL",
                "MUJOCO_EGL_DEVICE_ID",
                "CUDA_VISIBLE_DEVICES",
                "OPENBLAS_NUM_THREADS",
                "NUMBA_CACHE_DIR",
                "LANG",
            )
        }
        self.child = await asyncio.create_subprocess_exec(
            str(binary),
            "-u",
            self.script,
            args.case,
            str(args.seed),
            str(args.record or ""),
            "front" if args.front_only else "multi",
            "rgbd" if args.visual_handles else "state",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            env=env,
            limit=2**20,
        )
        return await self.receive()

    async def receive(self):
        data = await self.child.stdout.readline()
        if not data:
            raise RuntimeError("servo disconnected")
        return json.loads(data)

    async def step(self, **msg):
        self.child.stdin.write(json.dumps(msg).encode() + b"\n")
        await self.child.stdin.drain()
        return await self.receive()

    async def close(self):
        if hasattr(self, "child"):
            self.child.stdin.close()
            try:
                await asyncio.wait_for(self.child.wait(), 5)
            except TimeoutError:
                self.child.kill()
                await self.child.wait()


class Session:
    def __init__(self, args, brain):
        self.args = args
        self.brain = brain
        self.origin = time.monotonic()
        self.events = []
        self.epoch = 0
        self.tick = 0
        self.count = 0
        self.phase = "open"
        self.frames = deque(maxlen=600)
        self.offline = set()
        self.end = asyncio.Event()
        self.travel = asyncio.Event()
        self.jobs = set()
        self.active = self.plan = self.draft = None
        self.pending_hold = self.spoken = self.veto = False
        self.quiet = 3
        self.wait_clear = False
        self.clear_count = 0
        self.monitor = None
        self.next_watch = 0
        self.earliest = 0
        self.status = "running"
        self.destination = None
        self.moving = False
        self.step_motion = False
        self.contact = False
        self.green = None
        self.green_tick = -1
        self.retried = False
        self.stopping = None
        self.goal = args.case if args.case in ("free", "dual", "dual_high") else "stack"

        if args.case == "dual_stop":
            self.goal = "dual"

    def log(self, event, **data):
        self.events.append(
            {
                "ms": round((time.monotonic() - self.origin) * 1000, 3),
                "tick": self.tick,
                "epoch": self.epoch,
                "event": event,
                **data,
            }
        )

    def finish(self, status):
        if not self.end.is_set():
            self.status = status
            self.end.set()
            self.log("finish", status=status)

    def spawn(self, job):
        task = asyncio.create_task(job)
        self.jobs.add(task)
        task.add_done_callback(self.jobs.discard)
        return task

    def invalidate(self, source):
        self.epoch += 1
        self.plan = self.active = self.draft = None
        self.quiet = 0
        self.pending_hold = True
        self.wait_clear = False
        self.stopping = None
        self.log("interrupt", source=source)

    def propose(self, goal, past=None):
        self.count += 1
        index = None
        frames = [self.frames[-1]]
        if goal == "return":
            pool = [
                f
                for f in self.frames
                if self.args.raw_history or f.seq not in self.offline
            ]
            if not pool:
                self.finish("ask")
                return None
            samples = [pool[round(i * (len(pool) - 1) / 8)] for i in range(9)]
            index = {f.seq: f for f in samples}
        if past:
            frames.append(past)
        p = Plan(goal, self.phase, self.count, self.epoch, frames, index)
        self.log("request", n=p.number, goal=goal, seq=[f.seq for f in frames])
        self.spawn(self.produce(p))
        return p

    async def produce(self, p):
        started = False
        try:
            async for part in decide(self.brain, p):
                if p.epoch != self.epoch or p.failed or self.end.is_set():
                    continue
                if not started:
                    started = True
                    self.log("delta", n=p.number)
                try:
                    p.feed(part)
                except ValueError as exc:
                    self.log(
                        "invalid",
                        n=p.number,
                        kind=type(exc).__name__,
                        remaining=len(p.steps),
                    )
                    p.failed = True
            self.log("eos", n=p.number)
            if p.epoch != self.epoch or self.end.is_set():
                self.log("discard", n=p.number)
            elif not p.failed:
                p.feed("", final=True)
        except Exception as exc:  # noqa: BLE001 - reject transport and protocol failures
            self.log("model_fault", kind=type(exc).__name__, n=p.number)
            p.failed = True

    def start(self, goal):
        self.goal = goal
        self.log("goal", goal=goal)
        if goal == "stop":
            self.stopping = "stopped"
        elif (
            self.args.case.startswith("dual")
            and goal not in ("dual", "dual_high")
            or self.phase not in ("open", "held")
            or (goal == "return" and self.phase != "held")
        ):
            self.stopping = "ask"
        elif self.draft and self.draft.goal == goal and self.draft.phase == self.phase:
            self.log("reuse", n=self.draft.number)
            self.plan = self.draft
        else:
            self.plan = self.propose(goal)

    def redirect(self, target, source):
        self.invalidate(source)
        self.start(translate(target))

    def speech_start(self):
        self.spoken = True
        self.veto = False
        self.log("onset")
        self.invalidate("voice")

    def partial(self, target):
        self.log("partial", target=target)
        if target == "stop":
            self.veto = True
        if not target or self.veto or self.phase != "held":
            return
        goal = translate(target)
        if not self.draft or goal != self.draft.goal:
            self.draft = self.propose(goal)
            if self.draft:
                self.log("prepare", n=self.draft.number, goal=goal)

    def speech_end(self, target):
        self.log("final", goal=target)
        if not target or (self.veto and target != "stop"):
            self.stopping = "ask"
            return
        self.start(translate(target))

    def next_command(self):
        if self.pending_hold:
            self.pending_hold = False
            self.log("hold_sent")
            return {"hold": True}
        if self.quiet < 3:
            return {}
        if self.stopping:
            self.finish(self.stopping)
            return {}
        p = self.plan
        if not p or p.epoch != self.epoch:
            return {}
        if p.failed:
            self.invalidate("rejected")
            self.stopping = "rejected"
            self.log("reject", n=p.number)
            self.pending_hold = False
            return {"hold": True}
        if self.active or (self.args.serial and not p.done):
            return {}
        if not p.pending:
            if p.done:
                self.finish("done")
            return {}
        skill = p.pending.popleft()
        if skill == "ask":
            self.finish("ask")
            return {}
        if skill == "recall":
            seq = p.chosen
            self.log("recall", seq=seq, candidates=list(p.index))
            self.plan = self.propose("restore", p.index[seq])
            self.plan.chosen = seq
            return {}
        if p.goal == "free" and skill in ("left", "right") and not self.args.image_only:
            if (
                self.green is None
                or self.tick - self.green_tick > 16
                or abs(self.green) < 1
            ):
                self.finish("uncertain_side")
                return {}
            side = "right" if self.green > 0 else "left"
            self.log("side_check", green_y_mm=self.green, proposal=skill)
            if skill == side:
                if self.retried:
                    self.finish("conflict")
                    return {}
                self.retried = True
                self.plan = self.propose("free")
                self.plan.green_side = side
                return {}
        self.active = skill
        self.step_motion = False
        self.log("act", skill=skill, n=p.number)
        if skill in ("stack", "restore", "left", "right", "raise", "raise_high"):
            self.destination = skill
        return {"verb": skill, "seq": p.chosen}

    async def watch(self, epoch, frames):
        prompt = """Monitor the single-arm tabletop. Is a vivid blue rectangular obstacle covering
the green block in the most recent front view? First panel is the front, second is the wrist.
Ignore the gripper. Answer only HOLD if the blue obstacle is visible, otherwise CLEAR."""
        try:
            answer = "".join(
                [part async for part in self.brain.generate(prompt, frames, None)]
            ).strip()
            valid = epoch == self.epoch and not self.end.is_set()
            self.log(
                "watch",
                fresh=valid,
                answer=answer if answer in ("HOLD", "CLEAR") else "invalid",
            )
            if valid and answer == "HOLD":
                self.invalidate("monitor")
                self.stopping = "watch_hold"
        except Exception as exc:  # noqa: BLE001 - local guards stay active
            self.log("monitor_error", kind=type(exc).__name__)

    def capture(self, state):
        if "jpeg" not in state:
            return
        self.frames.append(
            ScreenFrame(base64.b64decode(state["jpeg"]), 768, 288, seq=self.tick)
        )
        if state.get("offline"):
            self.offline.add(self.tick)
        if state.get("green_y_mm") is not None:
            self.green = state["green_y_mm"]
            self.green_tick = self.tick
        self.log("frame", blocked=state["blocked"], seen=state["seen"])
        if self.wait_clear:
            self.clear_count = (
                self.clear_count + 1 if state["seen"] and not state["blocked"] else 0
            )
            if self.clear_count >= 3 and self.quiet >= 3:
                self.wait_clear = False
                self.earliest = self.tick
                self.log("clear")
                self.start("stack")
        if (
            self.brain.remote
            and self.args.watch_hz
            and self.plan
            and self.goal == "stack"
            and self.brain.requests < self.brain.limit - 3
            and time.monotonic() >= self.next_watch
            and (not self.monitor or self.monitor.done())
        ):
            self.next_watch = time.monotonic() + 1 / self.args.watch_hz
            recent = [f for f in list(self.frames)[-5::2] if f.seq >= self.earliest]
            if recent:
                self.log("watch_send", seq=[f.seq for f in recent])
                self.monitor = self.spawn(self.watch(self.epoch, recent))

    def update(self, sent, state, epoch):
        self.tick = state["tick"]
        if "fault" in state:
            self.log("guard", reason=state["fault"])
            self.finish("rejected")
            return
        self.phase = state["phase"]
        self.contact = state["contact"]
        self.capture(state)
        if epoch != self.epoch:
            return
        if sent.get("hold"):
            self.log("hold", speed=state["speed"])
        if self.quiet < 3:
            self.quiet = self.quiet + 1 if state["speed"] < 0.01 else 0
            if self.quiet == 3:
                self.log("settled", speed=state["speed"])
        if self.active and not self.step_motion and state["speed"] > 0.005:
            self.step_motion = True
            self.moving = True
            self.log("motion", skill=self.active)
        if state.get("completed"):
            self.log("completed", skill=state["completed"])
            self.active = None
        if state.get("cue"):
            self.travel.set()
            self.log("cue")
            if self.args.case in ("return", "search", "stop", "switch", "dual_stop"):
                goal = {"return": "return", "search": "return", "switch": "left"}.get(
                    self.args.case, "stop"
                )
                self.redirect(goal, "fixture")
        if state.get("fixture"):
            self.log("fixture", kind=state["fixture"])
        if state.get("removed"):
            self.log("removed")
        if state.get("alert"):
            self.invalidate(state["alert"])
            if state["alert"] == "moved":
                self.earliest = self.tick
                self.start("stack")
            elif self.args.case == "clear":
                self.wait_clear = True
                self.clear_count = 0
            else:
                self.stopping = "blocked"

    async def run(self, pipe, first, decoder):
        self.origin = time.monotonic()
        self.capture(first)
        if first.get("offline"):
            self.log("blackout")
            while first.get("offline", True):
                first = await pipe.step()
                self.tick = first["tick"]
                self.capture(first)
                if not self.args.fast:
                    await asyncio.sleep(0.05)
            self.log("online")
        self.log("ready")
        if not self.args.listen:
            self.start(self.goal)
        input_task = None
        if decoder:
            input_task = asyncio.create_task(
                listen(self, self.args.source, decoder, self.args.threshold)
            )
        if self.args.interactive:
            input_task = asyncio.create_task(keyboard(self))
        try:
            while not self.end.is_set():
                now = time.monotonic()
                if input_task and input_task.done():
                    input_task.result()
                sent = self.next_command()
                if self.end.is_set():
                    break
                epoch = self.epoch
                state = await pipe.step(**sent)
                self.update(sent, state, epoch)
                if not self.args.fast:
                    await asyncio.sleep(max(0, 0.05 - time.monotonic() + now))
                else:
                    await asyncio.sleep(0)
        finally:
            if input_task:
                input_task.cancel()
                await asyncio.gather(input_task, return_exceptions=True)

    def report(self, score):
        case = self.args.case
        expected = {
            "switch": "left",
            "block": "blocked",
            "dual_stop": "stopped",
            "stop": "stopped",
            "dual": "stable",
            "dual_high": "stable",
            "free": score.get("free_target"),
            "return": "return",
            "search": "return",
        }.get(case, "stack")
        if self.args.interactive or self.args.source:
            expected = self.args.expect
        passed = None
        if expected in ("stopped", "blocked"):
            passed = self.status == expected and (
                not self.travel.is_set() or self.contact
            )
        elif expected in ("stack", "stable"):
            passed = self.status == "done" and score["stable"]
        elif expected:
            passed = (
                self.status == "done"
                and score[expected + "_mm"] < 20
                and self.phase == "done"
                and not self.contact
            )

        if case in ("clear", "shift", "return"):
            key = {"clear": "clear", "shift": "interrupt", "return": "recall"}[case]
            passed = passed and any(e["event"] == key for e in self.events)
        if case == "search":
            online = next(e["tick"] for e in self.events if e["event"] == "online")
            passed = passed and any(
                e["event"] == "recall" and e["seq"] >= online for e in self.events
            )
        if self.args.cue and passed is not None:
            passed = passed and self.spoken
        return {
            "case": case,
            "seed": self.args.seed,
            "backend": self.args.backend,
            "serial": self.args.serial,
            "visual_handles": self.args.visual_handles,
            "fast": self.args.fast,
            "status": self.status,
            "passed": passed,
            "expected": expected,
            "destination": self.destination,
            "requests": self.brain.requests,
            "contact": self.contact,
            **score,
            **metrics(self.events),
        }


def translate(goal):
    return {"A": "left", "B": "right", "C": "stack"}.get(goal, goal)


def metrics(events):
    def first(kind, after=-1):
        return next(
            (e["ms"] for e in events if e["event"] == kind and e["ms"] >= after), None
        )

    def diff(start, end):
        if start is not None and end is not None:
            return round(end - start, 3)

    act = first("act")
    move = first("motion")
    eos = first("eos")
    change = first("interrupt")
    elapsed = first("finish")
    frame_count = sum(e["event"] == "frame" for e in events)
    return {
        "motion_ms": diff(first("goal"), move),
        "act_ms": diff(first("goal"), act),
        "early": move < eos if move is not None and eos is not None else None,
        "dispatch_early": act < eos if act is not None and eos is not None else None,
        "hold_ms": diff(change, first("hold")),
        "settled_ms": diff(change, first("settled")),
        "next_ms": diff(change, first("act", change)) if change is not None else None,
        "redirect_motion_ms": diff(change, first("motion", change))
        if change is not None
        else None,
        "prepare_lead_ms": diff(first("prepare"), first("final")),
        "recall_seq": next((e["seq"] for e in events if e["event"] == "recall"), None),
        "reused": first("reuse") is not None,
        "elapsed_ms": elapsed,
        "frames": frame_count,
        "camera_hz": round((frame_count - 1) * 1000 / elapsed, 2) if elapsed else None,
        "monitors": sum(e["event"] == "watch" and e["fresh"] for e in events),
    }


async def episode(args):
    decoder = Recognizer(args.asr_model) if args.source else None
    brain = Brain(args.backend, args.max_requests)
    s = Session(args, brain)
    pipe = Bridge()
    try:
        initial = await asyncio.wait_for(pipe.start(args), 60)
        try:
            await asyncio.wait_for(s.run(pipe, initial, decoder), args.timeout)
        except TimeoutError:
            s.finish("timeout")
            return s.report({"stable": False}), s.events
        score = await pipe.step(finish=True)
        return s.report(score), s.events
    finally:
        s.end.set()
        await pipe.close()
        await asyncio.gather(*list(s.jobs), return_exceptions=True)
        await brain.close()
