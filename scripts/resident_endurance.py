"""Wall-clock soak test of an isolated local resident. Stop on the first integrity failure."""

import argparse
import hashlib
import json
import math
import os
import signal
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

from scripts.resident_check import command, rss


def utc():
    return datetime.now(UTC).isoformat(timespec="seconds")


def check_episode(row, status, index, worker, previous_tick):
    attempts = row["attempts"]
    if (
        row["status"] != "verified"
        or row["requests"]
        or not worker
        or row["worker"] != worker
        or status["worker"] != worker
        or status["tasks"] != index
        or status["retained"] != min(16, index)
        or row["reference"] != (index - 1 or None)
        or row["goal"] != ("left" if index % 2 else "right")
        or len(attempts) != 1 + (index % 6 == 0)
    ):
        raise RuntimeError("episode invariant")
    for a in attempts:
        if a["start_tick"] != previous_tick or a["end_tick"] <= previous_tick:
            raise RuntimeError("discontinuous physics ticks")
        previous_tick = a["end_tick"]
    if not attempts[-1]["score"] or attempts[-1]["after"] != row["goal"]:
        raise RuntimeError("wrong landing")
    if index % 6 == 0 and (attempts[0]["decision"] != "retry" or attempts[0]["score"]):
        raise RuntimeError("missing recovery")
    return previous_tick


def fingerprint():
    paths = [
        Path("scripts/resident_endurance.py"),
        Path("benchmarks/arms/table_worker.py"),
        Path("benchmarks/arms/worker.py"),
        Path("embodied/panda/session.py"),
        *sorted(Path("embodied/resident").glob("*.py")),
    ]
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def monitor(folder, duration, interval):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    home = folder / "state"
    start = time.monotonic()
    summary = {
        "started_utc": utc(),
        "duration_s": duration,
        "interval_s": interval,
        "expected": math.ceil(duration / interval),
        "verified": 0,
        "checks": 0,
        "max_gap_s": 0,
        "backend": "local",
        "status": "running",
        "sha256": fingerprint(),
    }

    def record():
        summary.update(updated_utc=utc(), elapsed_s=round(time.monotonic() - start, 3))
        tmp = folder / "status.tmp"
        tmp.write_text(json.dumps(summary, indent=2) + "\n")
        tmp.replace(folder / "status.json")

    record()
    proc = None
    try:
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("DASHSCOPE_API_KEY", "BAILIAN_BASE_URL")
        }
        proc = subprocess.Popen(
            [
                "./run.sh",
                "resident",
                "--home",
                str(home),
                "serve",
                "--diagnostics",
                "--fast",
                "--backend",
                "local",
                "--keep",
                "16",
                "--timeout",
                "110",
            ],
            env=env,
            stdin=subprocess.DEVNULL,
        )
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError("service down")
            if (home / "agent.sock").is_socket():
                break
            time.sleep(0.1)
        else:
            raise TimeoutError("startup")
        start = time.monotonic()
        summary["started_utc"] = utc()
        worker = None
        tick = 0
        previous = start
        with (folder / "events.jsonl").open("x", buffering=1) as log:

            def heartbeat():
                nonlocal previous
                now = time.monotonic()
                state = command(home, "status")
                gap = round(now - previous, 3)
                previous = now
                summary["max_gap_s"] = max(summary["max_gap_s"], gap)
                if (
                    proc.poll() is not None
                    or state["pid"] != proc.pid
                    or state["worker"] != worker
                    or state["status"] != "idle"
                    or state["backend"] != "local"
                    or gap > 120
                ):
                    raise RuntimeError("health check failed")
                summary["checks"] += 1
                summary.update(
                    agent_rss_kib=rss(proc.pid),
                    sim_rss_kib=rss(worker),
                    uptime_s=state["uptime_s"],
                )
                print(
                    json.dumps(
                        {
                            "utc": utc(),
                            "kind": "health",
                            "time": state["uptime_s"],
                            "agent_kib": summary["agent_rss_kib"],
                            "sim_kib": summary["sim_rss_kib"],
                            "tasks": state["tasks"],
                        }
                    ),
                    file=log,
                )
                record()
                return state

            def wait_until(deadline):
                while (left := deadline - time.monotonic()) > 0:
                    time.sleep(min(30, left))
                    heartbeat()

            heartbeat()
            for i in range(1, summary["expected"] + 1):
                wait_until(start + (i - 1) * interval)
                if time.monotonic() >= start + duration:
                    raise RuntimeError("missed task")
                task = (
                    {"action": "left", "seed": 2101}
                    if i == 1
                    else {"action": "opposite", "tag": "last"}
                )
                row = command(home, "run", **task, save="last", fault=i % 6 == 0)
                print(
                    json.dumps(
                        {
                            "utc": utc(),
                            "kind": "task",
                            "episode": {k: v for k, v in row.items() if k != "worker"},
                        }
                    ),
                    file=log,
                )
                if i == 1:
                    worker = row.get("worker")
                state = heartbeat()
                tick = check_episode(row, state, i, worker, tick)
                summary.update(verified=i, last_tick=tick, retained=state["retained"])
                record()
            wait_until(start + duration)
            heartbeat()
            if summary["uptime_s"] < duration:
                raise RuntimeError("short uptime")
            command(home, "shutdown")
            if proc.wait(timeout=15) != 0:
                raise RuntimeError("unclean shutdown")
            summary["status"] = "passed"
    except BaseException as exc:
        summary.update(status="failed", error=type(exc).__name__)
        raise
    finally:
        record()
        if proc and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def stop(*_args):
    raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--seconds", type=int, default=86400)
    parser.add_argument("--interval", type=int, default=300)
    args = parser.parse_args()
    if min(args.seconds, args.interval) < 1:
        parser.error("positive duration and interval required")
    signal.signal(signal.SIGTERM, stop)
    monitor(args.folder, args.seconds, args.interval)
