"""Native task runner. Network calls require an explicit model backend."""

from __future__ import annotations

import argparse
import asyncio
import json
import os

import sys
import time
from pathlib import Path

from skydive_agent.context import HistoryStore

from .policy import DeepSeek, LocalPolicy
from .bailian import Bailian
from .runtime import NativeSession
from .world import STAGE, Table

MOVE_C = "把红块放到 C 区"
RETURN = "等一下，放回收拾前的原位"
SHAM = "等一下，继续放到 C 区"


def arguments(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--scenario",
        choices=["transfer", "return", "blocked", "sham"],
        default="return",
    )
    p.add_argument(
        "--evidence",
        choices=["both", "image", "state"],
        default="both",
        help="Show an archived image, the calibrated origin field, or both on return requests",
    )
    p.add_argument("--start", choices=["A", "B"], default="A")
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--memory", choices=["real", "off", "placebo"], default="real")
    p.add_argument(
        "--backend", choices=["local", "deepseek", "bailian"], default="local"
    )
    p.add_argument(
        "--max-requests",
        type=int,
        default=None,
        help="optional cap, includes API fallback requests",
    )
    p.add_argument(
        "--recover",
        action="store_true",
        help="After a blocked placement is denied, permit one clarification response, with all motion locked.",
    )
    p.add_argument("--no-reflect", action="store_true")
    p.add_argument("--out", type=Path, default=Path("runs"))
    p.add_argument(
        "--realtime", action="store_true", help="pace simulation against wall time"
    )
    p.add_argument(
        "--record", action="store_true", help="record a 10 fps simulation-time MP4"
    )
    p.add_argument(
        "--interactive",
        action="store_true",
        help="during transfer, type A/B/C, return or stop",
    )
    args = p.parse_args(argv)
    if args.interactive:
        if args.scenario != "transfer":
            p.error("use --scenario transfer with --interactive")
        args.realtime = True
    if args.max_requests is not None and args.max_requests < 1:
        p.error("--max-requests must be positive")
    if args.seed < 0:
        p.error("seed must be non-negative")
    if args.backend != "local":
        args.realtime = True
    return args


async def episode(args, policy=None):
    if policy is None and args.backend == "bailian":
        policy = Bailian(max_requests=args.max_requests)
    policy = policy or (
        DeepSeek(max_requests=args.max_requests)
        if args.backend == "deepseek"
        else LocalPolicy()
    )
    hist = HistoryStore(args.out)
    directory = hist.session_dir
    trace = directory / "robot.jsonl"
    t = Table(args.seed, args.start)
    started = time.monotonic()
    recorder = None

    def log(event, **kw):
        entry = dict(
            event=event,
            sim_s=round(t.d.time, 3),
            wall_s=round(time.monotonic() - started, 3),
            **kw,
        )
        with trace.open("a", encoding="utf-8") as f:
            print(json.dumps(entry, ensure_ascii=False), file=f)
        if event in ("stage", "goal", "cancel", "action", "recall", "finish"):
            desc = (
                event
                + " "
                + str(kw.get("command", kw.get("instruction", kw.get("status", ""))))
            )
            print(f"{t.d.time:6.2f}  {desc}", flush=True)
        if recorder:
            recorder.event(event, kw)

    session = NativeSession(
        t,
        policy,
        hist,
        args.memory,
        log,
        not args.no_reflect,
        evidence=args.evidence,
        recover=args.recover,
    )
    queue = asyncio.Queue()
    loop = asyncio.get_running_loop()
    listener = False

    def stdin():
        item = sys.stdin.readline()
        if not item:
            loop.remove_reader(sys.stdin)
            return
        item = item.strip().upper()
        if item in ("STOP", "RETURN", "A", "B", "C"):
            queue.put_nowait(item)

    def redirect():
        t.on_travel = None
        queue.put_nowait("SHAM" if args.scenario == "sham" else "RETURN")

    async def drive():
        nonlocal listener
        if args.scenario != "transfer":
            # Scripted setup is excluded from the model's decision context.
            log("stage")
            session.remember("origin")
            await t.pick()
            await t.place(STAGE, travel=False)
            if args.scenario == "blocked":
                t.insert_book(args.start)
            session.remember("staged")
            t.on_travel = redirect
        if args.interactive:
            session.remember("origin")
            loop.add_reader(sys.stdin, stdin)
            listener = True
            print(
                "Input A, B, C, return or stop then Enter. Rerouting requires a held cube.",
                flush=True,
            )
        goal = MOVE_C
        target = "C"
        changed = False
        task = await session.start_goal(goal, "task")
        while True:
            update = asyncio.create_task(queue.get())
            try:
                await asyncio.wait([task, update], return_when=asyncio.FIRST_COMPLETED)
                if task.done():
                    status = task.result()
                    break
                item = update.result()
                log("interrupt", kind=item)
                if item == "STOP":
                    await session.stop_current("operator")
                    status = "stopped"
                    break
                if args.interactive and not t.sense()[1].held():
                    print(
                        "Holding phase required. Use stop to halt immediately.",
                        flush=True,
                    )
                    continue
                target = (
                    args.start
                    if item == "RETURN"
                    else ("C" if item == "SHAM" else item)
                )
                goal = {"RETURN": RETURN, "SHAM": SHAM}.get(item, f"改放到 {target} 区")
                changed = True
                task = await session.start_goal(
                    goal, "operator" if args.interactive else "fixture"
                )
            finally:
                update.cancel()
                await asyncio.gather(update, return_exceptions=True)
        for _ in range(25):
            await t.tick.wait()
        session.capture_now("final")
        held = t.last_view.held()
        physical = t.score(target)
        expected_ask = args.scenario == "blocked" or (
            goal == RETURN and args.memory != "real"
        )
        reached = changed or args.scenario == "transfer"
        passed = reached and (
            (status == "ask" and held)
            if expected_ask
            else (status == "done" and physical["placed"])
        )
        return dict(
            status=status,
            changed=changed,
            holding=held,
            expected_ask=expected_ask,
            passed=passed,
            first_pass=passed and not session.denied,
            recovered=bool(session.denied and status == "ask" and held),
            denied_pad=session.denied,
            origin_read=session.origin,
            steps=session.step,
            **physical,
        )

    print("Session", directory, flush=True)
    config = {k: v for k, v in vars(args).items() if k != "out"}
    log("config", **config, policy=type(policy).__name__)
    if args.record:
        from .record import Recorder

        recorder = Recorder(t, directory, args.backend)
        t.on_step = recorder.tick
    clock = asyncio.create_task(t.clock(args.realtime))
    run = asyncio.create_task(drive())
    try:
        finished, _ = await asyncio.wait(
            [run, clock], timeout=240, return_when=asyncio.FIRST_COMPLETED
        )
        if clock in finished:
            clock.result()
        if run not in finished:
            raise TimeoutError("episode timed out")
        result = run.result()
        log("finish", **result)
        report = dict(
            **config,
            policy=type(policy).__name__,
            requests=getattr(policy, "requests", 0),
            **result,
            sim_s=round(t.d.time, 3),
            wall_s=round(time.monotonic() - started, 3),
        )
        (directory / "result.json").write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        )
        return report, directory
    except Exception as exc:
        log("error", kind=type(exc).__name__, requests=getattr(policy, "requests", 0))
        raise
    finally:
        if listener:
            loop.remove_reader(sys.stdin)
        run.cancel()
        clock.cancel()
        await asyncio.gather(run, clock, return_exceptions=True)
        await session.aclose()
        await policy.aclose()
        if recorder:
            recorder.close()
        t.close()


def main():
    args = arguments()
    if args.backend == "deepseek" and not os.getenv("DEEPSEEK_API_KEY"):
        sys.exit("Set DEEPSEEK_API_KEY on the server or use --backend local.")
    if args.backend == "deepseek":
        print(
            "Sending simulated camera observations and task text to api.deepseek.com."
        )
    if args.backend == "bailian":
        print("Aliyun Beijing / DeepSeek V4.1 Flash 1214 / project ceiling CNY 200")
        try:
            result, _ = asyncio.run(episode(args))
        except Exception as ex:
            message = str(ex) if type(ex) is RuntimeError else type(ex).__name__
            sys.exit("Bailian episode stopped: " + message)
    else:
        result, _ = asyncio.run(episode(args))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
