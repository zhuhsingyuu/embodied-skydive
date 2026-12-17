"""Validate schedules, event order and measured outcomes using only the standard library."""

import argparse
import csv
import gzip
import itertools
import json
from pathlib import Path
from statistics import median

from panda_suite import EXTRA, PARTS, scenarios

ROOT = Path(__file__).resolve().parents[1]


def expected_runs():
    expected = {}
    for shard in PARTS:
        for name, seed, options in scenarios(shard, Path(".")):
            key = f"{shard}-{name}-{seed}"
            expected[key] = ("speech" if shard == "voice" else name, seed, options)
    return expected


def verify(data):
    expected = expected_runs()
    if set(expected) != set(data):
        raise ValueError(f"check trial IDs {set(expected) ^ set(data)}")
    rows = []
    for key, (task, seed, options) in expected.items():
        r = data[key]["result"]
        events = data[key]["events"]

        def check(ok, field, trial=key):
            if not ok:
                raise ValueError(f"invalid {field} in {trial}")

        case = options[options.index("--case") + 1] if "--case" in options else "stack"
        check(r["seed"] == seed and r["case"] == case, "case")
        check(not r["fast"] and r["backend"] == "bailian", "backend")
        check(r["serial"] == ("--serial" in options), "mode")
        check(all(e["ms"] <= f["ms"] for e, f in itertools.pairwise(events)), "clock")
        kinds = [e["event"] for e in events]
        check(sum(e["event"] == "frame" for e in events) == r["frames"], "frames")
        check(
            next(e["status"] for e in events if e["event"] == "finish") == r["status"],
            "status",
        )
        epoch = 0
        for e in events:
            if e["event"] == "interrupt":
                epoch += 1
            if e["event"] == "act":
                check(e["epoch"] == epoch, "stale action")
        if "motion" in kinds:
            times = {
                k: events[kinds.index(k)]["ms"]
                for k in ("goal", "act", "motion", "eos")
            }
            check(
                abs(times["motion"] - times["goal"] - r["motion_ms"]) < 0.001, "latency"
            )
            check((times["motion"] < times["eos"]) == r["early"], "first motion")
            check((times["act"] < times["eos"]) == r["dispatch_early"], "dispatch")
        if task == "speech":
            check("onset" in kinds and "final" in kinds, "audio")
            check(
                "act" not in kinds[kinds.index("onset") : kinds.index("final")],
                "unconfirmed action",
            )
            check(
                r["expected"] == options[options.index("--expect") + 1], "speech goal"
            )
        if case == "search" and ("recall" in kinds or r["passed"]):
            online = events[kinds.index("online")]["tick"]
            rec = events[kinds.index("recall")]
            if task != "raw-recall":
                check(min(rec["candidates"]) >= online, "offline evidence")
            if r["passed"]:
                check(rec["seq"] >= online, "unusable memory")
        if task.startswith("side-") and r["passed"]:
            checks = [e for e in events if e["event"] == "side_check"]
            check(1 <= len(checks) <= 2, "side checks")
            check(
                checks[-1]["proposal"] == r["free_target"] == r["destination"],
                "corrected placement",
            )
        if r["passed"]:
            goal = r["expected"]
            if goal in ("stopped", "blocked"):
                check(
                    r["status"] == goal and r["contact"] and "settled" in kinds, "halt"
                )
            elif goal in ("stable", "stack"):
                check(
                    r["status"] == "done" and r["last_ten"] == "1111111111", "stability"
                )
            else:
                check(
                    r["status"] == "done" and not r["contact"] and r[goal + "_mm"] < 20,
                    "placement",
                )
            if goal == "return":
                rec = events[kinds.index("recall")]
                check(
                    rec["seq"] in rec["candidates"] and r["destination"] == "restore",
                    "recall",
                )
            if task == "clear":
                check(kinds.index("removed") < kinds.index("clear"), "clearance")
            if task == "shift":
                check(any(e.get("source") == "moved" for e in events), "shift")
            if task == "free":
                check(r["destination"] == r["free_target"], "visual choice")
        rows.append({"id": key, "task": task, **r})
    return rows


def summary(rows):
    for name in dict.fromkeys(r["task"] for r in rows):
        group = [r for r in rows if r["task"] == name]
        print(name, sum(bool(r["passed"]) for r in group), "/", len(group))
    primary = [r for r in rows if r["task"] not in {a[0] for a in EXTRA.values()}]
    print("Primary", sum(bool(r["passed"]) for r in primary), "/", len(primary))
    print("Failed", [r["id"] for r in rows if not r["passed"]])
    print("Requests", sum(r["requests"] for r in rows))
    for name, sample in [
        ("primary incremental", [r for r in primary if not r["serial"]]),
        ("stack", [r for r in rows if r["task"] == "stack"]),
        ("serial", [r for r in rows if r["serial"]]),
        ("voice", [r for r in rows if r["task"] == "speech"]),
    ]:
        print(
            name,
            "early dispatch",
            sum(bool(r["dispatch_early"]) for r in sample),
            "early motion",
            sum(bool(r["early"]) for r in sample),
            "/",
            len(sample),
        )
        for field in ("motion_ms", "hold_ms", "settled_ms", "camera_hz"):
            values = [r[field] for r in sample if r[field] is not None]
            if values:
                print(field, round(median(values), 2), f"(n={len(values)})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path)
    parser.add_argument("--data", type=Path, default=ROOT / "reports" / "panda")
    args = parser.parse_args()
    folder = args.data
    if args.collect:
        bundle = {
            p.stem: json.loads(p.read_text())
            for p in sorted(args.collect.glob("*.json"))
        }
        rows = verify(bundle)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "traces.json.gz").write_bytes(
            gzip.compress(json.dumps(bundle, separators=(",", ":")).encode(), mtime=0)
        )
        with (folder / "results.csv").open("w", newline="") as f:
            keys = list(dict.fromkeys(k for r in rows for k in r))
            writer = csv.DictWriter(f, fieldnames=keys, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    data = json.loads(gzip.decompress((folder / "traces.json.gz").read_bytes()))
    rows = verify(data)
    with (folder / "results.csv").open(newline="") as f:
        source = list(csv.DictReader(f))
    if len(source) != len(rows) or any(
        row.get(k) != ("" if v is None else str(v))
        for row, ref in zip(source, rows)
        for k, v in ref.items()
    ):
        raise ValueError("result table differs from traces")
    summary(rows)


if __name__ == "__main__":
    main()
