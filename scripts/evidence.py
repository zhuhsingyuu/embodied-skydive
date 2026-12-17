"""Rebuild the published tables or verify them offline. Python 3.10+, standard library."""

import argparse
import csv
import gzip
import io
import itertools
import json
import random
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[1]
CASES = ("transfer", "switch", "stop", "obstacle", "clear", "return")
MODES = ("fixed", "rgbd", "state", "lift", "lift_high")
SEEDS = range(101, 113)
ARM_SEEDS = range(301, 351)


def require(ok, text):
    if not ok:
        raise ValueError(text)


def read(path):
    with path.open(encoding="utf8", newline="") as fp:
        return list(csv.DictReader(fp))


def dump(rows):
    fp = io.StringIO()
    writer = csv.DictWriter(fp, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return fp.getvalue()


def name(row):
    return f"{row['seed']}-{row['case']}-{'serial' if row['serial'] == 'True' else 'stream'}"


def collect(runs, dest):
    rows = []
    traces = {}
    allowed = {
        "answer",
        "blocked",
        "candidates",
        "epoch",
        "event",
        "frames",
        "fresh",
        "goal",
        "kind",
        "last",
        "ms",
        "n",
        "pad",
        "predicted",
        "selected",
        "seq",
        "sim",
        "source",
        "speed",
        "status",
        "verb",
    }
    for seed in (101, 105, 109):
        folder = runs / "replication" / f"seed{seed}"
        for row in read(folder / "rows.csv"):
            key = name(row)
            events = json.loads((folder / (key + ".json")).read_text())
            require(all(set(e) <= allowed for e in events), "unexpected event field")
            traces[key] = events
            rows.append(row)
    arms = []
    for mode in MODES:
        arms += read(runs / f"arm-{mode}" / "rows.csv")
    for r in arms:
        r.pop("last_ten", None)
    hold = []
    for mode in ("lift", "lift_firm"):
        for seed in (401, 426):
            hold += read(runs / f"hold-{mode}-{seed}" / "rows.csv")
    validate_hold(hold)
    validate(rows, traces, arms)
    dest.mkdir(exist_ok=True, parents=True)
    (dest / "stream.csv").write_text(dump(rows))
    (dest / "arms.csv").write_text(dump(arms))
    (dest / "hold.csv").write_text(dump(hold))
    raw = json.dumps(traces, sort_keys=True, separators=(",", ":")).encode()
    (dest / "events.json.gz").write_bytes(gzip.compress(raw, mtime=0))


def flag(row, key):
    require(row[key] in ("True", "False"), f"missing boolean {key}")
    return row[key] == "True"


def validate(rows, traces, arms):
    expected = {
        (str(seed), case, str(serial))
        for seed in SEEDS
        for case in CASES
        for serial in (True, False)
    }
    keys = [(r["seed"], r["case"], r["serial"]) for r in rows]
    require(
        len(set(keys)) == len(keys) and set(keys) == expected,
        "incomplete or duplicated stream pair",
    )
    require(set(traces) == {name(r) for r in rows}, "missing or extra traces")
    for r in rows:
        label = name(r)
        log = traces[label]
        require(r["backend"] == "bailian" and not flag(r, "fast"), label)
        require(r["start"] == ("A" if int(r["seed"]) % 2 else "B"), label)
        require(all(a["ms"] <= b["ms"] for a, b in itertools.pairwise(log)), label)

        def first(kind, events=log):
            return next(e for e in events if e["event"] == kind)

        goal = first("goal")
        act = first("act")
        motion = first("motion")
        eos = next(e for e in log if e["event"] == "eos" and e["n"] == act["n"])
        require(first("finish")["status"] == r["status"], label)
        require(flag(r, "motion_before_eos") == (motion["ms"] < eos["ms"]), label)
        require(flag(r, "dispatch_before_eos") == (act["ms"] < eos["ms"]), label)
        for event, key in (
            (first("delta"), "first_delta_ms"),
            (act, "first_act_ms"),
            (motion, "first_motion_ms"),
        ):
            require(abs(event["ms"] - goal["ms"] - float(r[key])) < 0.001, label)
        if r["case"] in ("stop", "obstacle"):
            passed = r["status"] == (
                "stopped" if r["case"] == "stop" else "blocked"
            ) and flag(r, "held")
        else:
            passed = (
                r["status"] == "done"
                and r["observed"] == r["expected"]
                and not flag(r, "held")
            )
            if r["case"] == "clear":
                passed = passed and any(e["event"] == "clear" for e in log)
        require(flag(r, "passed") == passed, label)

    ids = [(int(r["seed"]), r["mode"]) for r in arms]
    require(
        len(set(ids)) == len(ids)
        and set(ids) == {(s, m) for s in ARM_SEEDS for m in MODES},
        "arm coverage",
    )
    poses = {}
    for r in arms:
        k = (r["seed"], r["mode"].startswith("lift"))
        pose = tuple(
            r[key] for key in ("a_x_mm", "a_y_mm", "b_x_mm", "b_y_mm", "yaw_deg")
        )
        require(poses.setdefault(k, pose) == pose, "unmatched initial conditions")
        require(
            not flag(r, "stable") or flag(r, "official"),
            "stability cannot exceed final success",
        )


def validate_hold(rows):
    expected = {
        (str(seed), mode) for seed in range(401, 451) for mode in ("lift", "lift_firm")
    }
    require(
        len(rows) == len(expected)
        and {(r["seed"], r["mode"]) for r in rows} == expected,
        "hold pairs",
    )
    initial = {}
    for r in rows:
        pose = tuple(r[k] for k in ("a_x_mm", "a_y_mm", "b_x_mm", "b_y_mm"))
        require(
            initial.setdefault(r["seed"], pose) == pose, "different handle positions"
        )
        tail = r["last_ten"]
        require(len(tail) == 10 and set(tail) <= {"0", "1"}, "invalid hold window")
        require(flag(r, "official") == tail.endswith("1"), "last sample")
        require(flag(r, "stable") == (tail == "1111111111"), "unstable lift")


def quantile(values, q):
    ordered = sorted(values)
    pos = (len(values) - 1) * q
    i = int(pos)
    return ordered[i] + (ordered[min(len(values) - 1, i + 1)] - ordered[i]) * (pos - i)


def summarize(rows, arms):
    print("STREAM     n  pass  motion<EOS    p50     p95    camera  monitor")
    for mode in ("False", "True"):
        group = [r for r in rows if r["serial"] == mode]

        def values(key, sample=group):
            return [float(r[key]) for r in sample]

        print(
            "serial" if mode == "True" else "stream",
            len(group),
            sum(flag(r, "passed") for r in group),
            sum(flag(r, "motion_before_eos") for r in group),
            *[round(quantile(values("first_motion_ms"), q), 2) for q in (0.5, 0.95)],
            round(median(values("camera_hz")), 2),
            round(median(values("monitor_hz")), 3),
        )
        print(
            {
                case: sum(flag(r, "passed") for r in group if r["case"] == case)
                for case in CASES
            }
        )
    times = {
        (int(r["seed"]), r["case"], r["serial"]): float(r["first_motion_ms"])
        for r in rows
    }
    gains = {
        seed: [times[seed, c, "True"] - times[seed, c, "False"] for c in CASES]
        for seed in SEEDS
    }
    diffs = [d for v in gains.values() for d in v]
    # Re-sample entire seed clusters, preserving the six tasks within each seed.
    rng = random.Random(2026)
    samples = [
        median(
            d for seed in rng.choices(list(SEEDS), k=len(SEEDS)) for d in gains[seed]
        )
        for _ in range(10000)
    ]
    print(
        "Earlier motion",
        sum(d > 0 for d in diffs),
        "/",
        len(diffs),
        "paired median ms",
        round(median(diffs), 2),
        "bootstrap 95% interval",
        [round(quantile(samples, q), 2) for q in (0.025, 0.975)],
    )
    print("Requests", sum(int(r["requests"]) for r in rows))
    print(
        "Failed cases", [(name(r), r["status"]) for r in rows if not flag(r, "passed")]
    )
    print("ARM     n   final   stable")
    for mode in MODES:
        group = [r for r in arms if r["mode"] == mode]
        print(
            mode,
            len(group),
            sum(flag(r, "official") for r in group),
            sum(flag(r, "stable") for r in group),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, metavar="RUNS")
    parser.add_argument("--data", type=Path, default=ROOT / "reports" / "replication")
    args = parser.parse_args()
    if args.collect:
        collect(args.collect, args.data)
    rows = read(args.data / "stream.csv")
    arms = read(args.data / "arms.csv")
    traces = json.loads(gzip.decompress((args.data / "events.json.gz").read_bytes()))
    validate(rows, traces, arms)
    hold = read(args.data / "hold.csv")
    validate_hold(hold)
    summarize(rows, arms)
    print("HOLDOUT     n   final   stable")
    for mode in ("lift", "lift_firm"):
        group = [r for r in hold if r["mode"] == mode]
        print(
            mode,
            len(group),
            sum(flag(r, "official") for r in group),
            sum(flag(r, "stable") for r in group),
        )


if __name__ == "__main__":
    main()
