"""Run a clock, RGB-D reflex, independent planner/monitor streams and one actuator."""

import asyncio
import time
from dataclasses import dataclass

import numpy as np

from ..runtime import read_origin
from ..world import PADS, STAGE, Table
from .brain import Brain, Camera
from .protocol import Decoder, Schedule
from .speech import Recognizer, keyboard, listen
from .vision import calibrate, predict


@dataclass
class Proposal:
    epoch: int
    goal: str
    held: bool
    index: dict
    queue: asyncio.Queue
    number: int


class Session:
    def __init__(self, table, brain, args):
        self.model = calibrate()
        self.clear_count = 0
        self.resume = None
        self.remove_at = None
        self.scene_after = 0
        self.t = table
        self.brain = brain
        self.args = args
        self.cam = Camera(table, args.fps)
        self.origin = time.monotonic()
        self.events = []
        self.epoch = self.number = 0
        self.goal = self.target = self.job = self.draft = None
        self.end = asyncio.Event()
        self.travel = asyncio.Event()
        self.settled = asyncio.Event()
        self.settled.set()
        self.pending = set()
        self.status = "waiting"
        self.spoken = False
        self.veto = False
        self.active = False
        self.quiet = 0
        self.triggered = False
        self.moving_n = None
        self.t.on_step = self.tick
        self.t.on_travel = self.fixture

    def log(self, event, **data):
        self.events.append(
            dict(
                event=event,
                ms=round(1000 * (time.monotonic() - self.origin), 3),
                sim=round(self.t.d.time, 4),
                seq=self.cam.seq,
                epoch=self.epoch,
                **data,
            )
        )

    def tick(self):
        if self.moving_n is not None and np.linalg.norm(self.t.d.qvel[:3]) > 0.005:
            self.log("motion", n=self.moving_n)
            self.moving_n = None
        if not self.settled.is_set():
            speed = float(np.linalg.norm(self.t.d.qvel[:3]))
            self.quiet = self.quiet + 1 if speed < 0.005 else 0
            if self.quiet == 3:
                self.settled.set()
                self.log("settled", speed=speed)
        if self.remove_at is not None and self.t.d.time >= self.remove_at:
            self.t.d.mocap_pos[0, :] = self.original
            self.remove_at = None
            self.log("removed")
        view = self.cam.tick()
        if not view:
            return
        pred = predict(self.t, self.cam.frames[-1], self.model)
        blocked = view.blocked | pred
        self.log("frame", blocked=sorted(view.blocked), predicted=sorted(pred))
        if self.resume:
            self.clear_count = 0 if self.resume in blocked else self.clear_count + 1
            if self.clear_count >= 3 and self.settled.is_set():
                goal, self.resume = self.resume, None
                self.scene_after = self.cam.seq - self.clear_count
                self.log("clear", pad=goal)
                self.start(goal)
            return
        if self.target in blocked:
            self.log("blocked", pad=self.target)
            pad = self.target
            self.invalidate("vision")
            if self.args.case == "clear":
                self.resume = pad
                self.clear_count = 0
            else:
                self.finish("blocked")
        elif (
            self.active
            and self.target
            and self.target in PADS
            and self.carrying
            and (min(view.touch) < 0.2 and view.tool[2] > 0.07 and view.fingers < 0.05)
        ):
            self.invalidate("contact")
            self.finish("lost_grip")

    def fixture(self):
        self.t.on_travel = None
        self.travel.set()
        self.triggered = True
        case = self.args.case
        if case in ("obstacle", "clear"):
            if case == "clear":
                self.original = self.t.d.mocap_pos[0, :].copy()
                self.remove_at = self.t.d.time + 0.6
            self.log("insert")
            self.t.insert_book("C")
        elif case in ("return", "switch", "stop"):
            next_goal = {"switch": ("B" if self.args.start == "A" else "A")}.get(
                case, case
            )
            self.redirect(next_goal, "fixture")

    def invalidate(self, source):
        self.epoch += 1
        self.moving_n = None
        self.resume = None
        self.target = self.goal = self.draft = None
        self.carrying = False
        self.log("interrupt", source=source)
        if self.job and not self.job.done():
            self.job.cancel()
        self.t.hold()
        self.settled.clear()
        self.quiet = 0
        self.log("hold")

    def finish(self, status):
        self.status = status
        self.target = None
        self.active = False
        self.log("finish", status=status)
        self.end.set()

    def start(self, goal, draft=None):
        self.status = "running"
        self.active = True
        self.carrying = False
        self.goal = goal
        self.target = goal if goal in PADS else None
        self.log("goal", goal=goal)
        self.job = asyncio.create_task(self.execute(goal, draft))

    def redirect(self, goal, source):
        self.invalidate(source)
        if goal == "stop":
            self.finish("stopped")
        else:
            self.start(goal)

    def speech_start(self):
        if self.end.is_set():
            return
        self.spoken = True
        self.veto = False
        self.log("onset")
        self.invalidate("voice")
        self.status = "listening"

    def partial(self, guess):
        if self.end.is_set():
            return
        self.log("partial", guess=guess)
        if guess == "stop":
            self.veto = True
        if self.veto:
            self.draft = None
            return
        if guess and (not self.draft or self.draft.goal != guess):
            # Speculate once per distinct hint. Only the final intent can consume.
            self.draft = self.propose(guess)
            self.log("prepare", goal=guess, n=self.draft.number)

    def speech_end(self, goal):
        if self.end.is_set():
            return
        self.log("final", goal=goal)
        if not goal or goal == "stop" or self.veto:
            self.finish("stopped" if goal == "stop" else "ask")
            return
        self.start(goal, self.draft)

    def propose(self, goal, past=None):
        self.number += 1
        view = self.t.sense()[1]
        index = self.cam.index() if goal == "return" and not past else {}
        p = Proposal(self.epoch, goal, view.held(), index, asyncio.Queue(), self.number)
        frames = self.cam.window(self.scene_after)
        self.log("request", n=p.number, frames=[f.seq for f in frames])
        tokens = self.brain.plan(self.t, goal, p.held, frames, index, past)
        producer = asyncio.create_task(self.produce(p, tokens))
        self.pending.add(producer)
        producer.add_done_callback(self.pending.discard)
        return p

    async def produce(self, p, tokens):
        # Drain rejected and stale SSE calls for billing. Never forward late commands.
        dec = Decoder()
        first = True
        error = False
        delayed = []
        try:
            async for part in tokens:
                if p.epoch != self.epoch or self.end.is_set() or error:
                    continue
                if first:
                    self.log("delta", n=p.number)
                    first = False
                try:
                    for cmd in dec.feed(part):
                        if self.args.serial:
                            delayed.append(cmd)
                        else:
                            p.queue.put_nowait(cmd)
                except ValueError:
                    error = True
                    p.queue.put_nowait("error")
            self.log("eos", n=p.number)
            if p.epoch != self.epoch or self.end.is_set():
                self.log("discard", n=p.number)
                return
            if not error:
                for cmd in delayed + list(dec.close()):
                    p.queue.put_nowait(cmd)
                p.queue.put_nowait(None)
        except Exception as exc:  # noqa: BLE001 - contain faults at the task boundary
            self.log("invalid", n=p.number, kind=type(exc).__name__)
            p.queue.put_nowait("error")

    async def perform(self, cmd, n):
        await self.settled.wait()
        view = self.t.sense()[1]
        if self.target in view.blocked or view.tool[2] < 0.07:
            raise ValueError("unsafe to resume from this pose")
        self.log("act", verb=cmd.verb, n=n)
        self.moving_n = n
        if cmd.verb == "pick":
            await self.t.pick()
            self.carrying = True
        else:
            self.carrying = True
            await self.t.place(PADS[cmd.pad])
            self.carrying = False
        self.log("completed", verb=cmd.verb, n=n)

    async def execute(self, goal, draft):
        try:
            await self.settled.wait()
            view = self.t.sense()[1]
            if not draft or (draft.goal, draft.held, draft.epoch) != (
                goal,
                view.held(),
                self.epoch,
            ):
                draft = self.propose(goal)
            else:
                self.log("reuse", n=draft.number)
            p = draft
            while True:
                gate = Schedule(self.target or goal, p.held, p.index)
                chosen = None
                while True:
                    cmd = await p.queue.get()
                    if p.epoch != self.epoch:
                        return
                    if cmd == "error":
                        raise ValueError("rejected stream")
                    if cmd is None:
                        if not gate.finished:
                            raise ValueError("truncated plan")
                        break
                    gate.accept(cmd)
                    self.log("accepted", n=p.number, verb=cmd.verb)
                    if cmd.verb == "ask":
                        self.t.hold()
                        self.finish("ask")
                        return
                    if cmd.verb == "recall":
                        chosen = p.index[cmd.seq]
                    else:
                        await self.perform(cmd, p.number)
                if not chosen:
                    self.finish("done")
                    return
                self.log("recall", selected=chosen.seq, candidates=list(p.index))
                self.target = read_origin(chosen, self.t)
                if not self.target or self.target in self.t.sense()[1].blocked:
                    self.finish("ask")
                    return
                p = self.propose(goal, past=chosen)
        except Exception as exc:  # noqa: BLE001 - contain faults at the task boundary
            self.log("fault", kind=type(exc).__name__)
            self.t.hold()
            self.finish("rejected")

    async def watch(self):
        last = 0
        while not self.end.is_set():
            await asyncio.sleep(0.02)
            if not self.target or self.cam.seq <= last:
                continue
            if self.brain.requests >= self.brain.limit - 3:
                self.log("watch_limit")
                return
            epoch, goal = self.epoch, self.target
            frames = self.cam.window(max(last, self.scene_after))
            last = frames[-1].seq
            sent = time.monotonic()
            self.log("watch_send", frames=[f.seq for f in frames])
            try:
                answer = await self.brain.watch(frames, goal)
                valid = (
                    epoch == self.epoch
                    and goal == self.target
                    and not self.end.is_set()
                )
                self.log("watch_reply", answer=answer, fresh=valid, last=last)
                if answer == "HOLD" and valid:
                    self.invalidate("watcher")
                    self.finish("watch_hold")
            except Exception as exc:  # noqa: BLE001 - contain faults at the task boundary
                self.log("watch_error", kind=type(exc).__name__)
                return
            delay = 1 / self.args.watch_hz - (time.monotonic() - sent)
            if delay > 0:
                try:
                    await asyncio.wait_for(self.end.wait(), delay)
                except TimeoutError:
                    pass

    async def scenario(self, decoder):
        await self.t.tick.wait()
        if self.args.case == "return":
            # Recorded prelude, excluded from command latency.
            await self.t.pick()
            await self.t.place(STAGE, travel=False)
        self.log("ready")
        if not self.args.listen:
            self.start("C")
        self.audio = None
        if self.args.interactive:
            self.audio = asyncio.create_task(keyboard(self))
            self.audio.add_done_callback(self.check)
        if decoder:
            self.audio = asyncio.create_task(
                listen(self, self.args.source, decoder, self.args.threshold)
            )
            self.audio.add_done_callback(self.check)
        await self.end.wait()
        await self.settled.wait()

    def check(self, task):
        if not task.cancelled() and task.exception():
            self.log("error", kind=type(task.exception()).__name__)
            self.invalidate("input_or_clock")
            self.settled.set()
            self.finish("error")

    async def run(self, decoder=None):
        clock = asyncio.create_task(self.t.clock(not self.args.fast))
        clock.add_done_callback(self.check)
        watcher = None
        if self.brain.remote and self.args.watch_hz:
            watcher = asyncio.create_task(self.watch())
        self.audio = None
        try:
            try:
                await asyncio.wait_for(self.scenario(decoder), self.args.timeout)
            except TimeoutError:
                self.invalidate("timeout")
                self.finish("timeout")
            return self.result()
        finally:
            tasks = [task for task in (self.job, self.audio, clock) if task]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            self.end.set()
            await asyncio.gather(*list(self.pending), *([watcher] if watcher else []))

    def result(self):
        case = self.args.case
        target = {
            "switch": ("B" if self.args.start == "A" else "A"),
            "return": self.args.start,
        }.get(case, "C")
        if self.args.source or self.args.interactive:
            target = self.args.expect
        held = self.t.sense()[1].held()
        if target == "stop" or (not self.args.source and case in ("stop", "obstacle")):
            wanted = "blocked" if case == "obstacle" else "stopped"
            target = wanted
            passed = self.status == wanted and (
                held if self.triggered else self.spoken or self.args.interactive
            )
        elif target:
            passed = self.status == "done" and self.t.score(target)["placed"]
            if not self.args.source and case != "transfer":
                passed = passed and self.triggered
                if case == "clear":
                    passed = passed and any(e["event"] == "clear" for e in self.events)
        else:
            passed = None
        return {
            "case": case,
            "backend": self.args.backend,
            "serial": self.args.serial,
            "fast": self.args.fast,
            "start": self.args.start,
            "seed": self.args.seed,
            "status": self.status,
            "held": held,
            "observed": self.t.last_view.pad() if not held else None,
            "expected": target,
            "passed": passed,
            "requests": self.brain.requests,
        }


async def episode(args):
    decoder = Recognizer(args.asr_model) if args.source else None
    calibrate()
    table = Table(args.seed, args.start)
    brain = Brain(args.backend, args.max_requests)
    try:
        session = Session(table, brain, args)
        result = await session.run(decoder)
        return result, session.events
    finally:
        table.close()
        await brain.close()
