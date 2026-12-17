"""Monotonic wall time. Missing milestones are null, never zero-imputed."""

import csv
import itertools
import json
from copy import copy

import numpy as np


def measure(events):
    def all_of(kind):
        return [e for e in events if e["event"] == kind]

    def first(kind, after=None, **fields):
        return next(
            (
                e
                for e in all_of(kind)
                if (not after or e["ms"] >= after["ms"])
                and all(e.get(k) == v for k, v in fields.items())
            ),
            None,
        )

    def duration(begin, end):
        if begin and end:
            return round(end["ms"] - begin["ms"], 3)

    start = first("goal")
    cmd = first("act")
    movement = first("motion")
    change = first("interrupt")
    new = first("act", change) if change else None
    onset = first("onset")
    prep = first("prepare")
    eos = first("eos", n=cmd["n"]) if cmd else None
    stop = first("finish")
    frames = [e for e in all_of("frame") if stop and e["ms"] <= stop["ms"]]
    replies = [e for e in all_of("watch_reply") if e["fresh"]]
    elapsed = duration(first("ready"), stop)
    ages = [
        duration(f, e) for e in all_of("act") if (f := first("frame", seq=e["seq"]))
    ]
    return {
        "first_delta_ms": duration(start, first("delta", start)),
        "first_act_ms": duration(start, cmd),
        "first_motion_ms": duration(start, movement),
        "motion_before_eos": movement["ms"] < eos["ms"] if movement and eos else None,
        "visual_inferences": sum("predicted" in f for f in frames),
        "dispatch_before_eos": cmd["ms"] < eos["ms"] if cmd and eos else None,
        "eos_minus_act_ms": duration(cmd, eos),
        "interrupt_to_hold_ms": duration(change, first("hold", change)),
        "interrupt_to_settled_ms": duration(change, first("settled", change)),
        "interrupt_to_next_act_ms": duration(change, new),
        "obstacle_to_hold_ms": duration(first("insert"), first("hold")),
        "speech_to_partial_ms": duration(onset, first("partial")),
        "preparation_lead_ms": duration(prep, first("final")),
        "prep_before_last_loud_chunk_ms": duration(prep, all_of("energy")[-1])
        if all_of("energy")
        else None,
        "speech_to_final_ms": duration(onset, first("final")),
        "final_to_act_ms": duration(first("final"), new),
        "reused": bool(first("reuse")),
        "recalled": bool(first("recall")),
        "elapsed_ms": elapsed,
        "camera_hz": round(
            1000 * (len(frames) - 1) / duration(frames[0], frames[-1]), 2
        )
        if len(frames) > 1
        else None,
        "max_frame_gap_ms": round(
            max((duration(a, b) for a, b in itertools.pairwise(frames)), default=0), 3
        ),
        "max_act_frame_age_ms": max(ages, default=None),
        "monitor_replies": len(replies),
        "monitor_errors": len(all_of("watch_error")),
        "monitor_hz": round(1000 * len(replies) / elapsed, 3) if elapsed else None,
    }


def aggregate(rows):
    def stats(values):
        return {
            "n": len(values),
            "p50": round(float(np.median(values)), 3),
            "p95": round(float(np.percentile(values, 95)), 3),
        }

    timings = {}
    for key in rows[0]:
        if key.endswith(("_ms", "_hz")):
            values = [r[key] for r in rows if r[key] is not None]
            if values:
                timings[key] = stats(values)
    return dict(
        n=len(rows),
        passed=sum(bool(r["passed"]) for r in rows),
        early=sum(r["dispatch_before_eos"] is True for r in rows),
        early_motion=sum(r["motion_before_eos"] is True for r in rows),
        requests=sum(r["requests"] for r in rows),
        monitor_errors=sum(r["monitor_errors"] for r in rows),
        **timings,
    )


def paired(rows):
    by_key = {
        (r["case"], r["seed"], r["start"], r["serial"]): r["first_motion_ms"]
        for r in rows
    }
    gains = []
    for (case, seed, start, serial), ms in by_key.items():
        other = by_key.get((case, seed, start, True))
        if not serial and ms is not None and other is not None:
            gains.append(other - ms)
    return {
        "n": len(gains),
        "earlier": sum(v > 0 for v in gains),
        "median_motion_saved_ms": round(float(np.median(gains)), 3) if gains else None,
    }


async def matrix(args, episode):
    out = args.out
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    with (out / "rows.csv").open("w", newline="") as fp:
        for rep in range(args.matrix):
            for i, case in enumerate(
                ("transfer", "switch", "stop", "obstacle", "clear", "return")
            ):
                for j in range(2):
                    a = copy(args)
                    a.case = case
                    a.start = ("A", "B")[rep % 2]
                    a.serial = bool((j + i + rep) % 2)
                    a.seed += rep
                    row, events = await episode(a)
                    row.update(measure(events))
                    if not rows:
                        writer = csv.DictWriter(fp, fieldnames=list(row))
                        writer.writeheader()
                    rows.append(row)
                    writer.writerow(row)
                    fp.flush()
                    name = f"{a.seed}-{case}-{'serial' if a.serial else 'stream'}"
                    (out / (name + ".json")).write_text(json.dumps(events))
                    print(name, row["status"], row["passed"], flush=True)
                    if row["status"] == "rejected" and row["first_delta_ms"] is None:
                        raise RuntimeError("no planner output, stopping batch")
    summary = {
        name: aggregate([r for r in rows if r["serial"] == flag])
        for flag, name in enumerate(("stream", "serial"))
    }
    summary["pairs"] = paired(rows)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return all(r["passed"] for r in rows) and not any(r["monitor_errors"] for r in rows)
