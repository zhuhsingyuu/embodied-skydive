"""Audit paired Panda, LIBERO, voice and motion trials using only the standard library."""

import argparse
import csv
import gzip
import io
import itertools
import json
from collections import Counter
from pathlib import Path
from statistics import median

GROUPS = (
    "noise",
    "adaptive",
    "extra",
    "pairs",
    "manipulation",
    "suites",
    "suites-b",
    "dynamics",
)
CASES = ("stack", "return", "clear", "shift", "free", "dual")
SPEECH = {
    "left": "left",
    "right": "right",
    "long": "right",
    "back": "return",
    "stop": "stopped",
}
SUITES = ("libero_spatial", "libero_object", "libero_goal", "libero_10")
ROOT = Path(__file__).resolve().parents[1]


def check(value, reason):
    if not value:
        raise ValueError(reason)


def events(d, key):
    r = d["result"]
    ev = d["events"]
    check(all(a["ms"] <= b["ms"] for a, b in itertools.pairwise(ev)), key)

    def first(kind):
        return next(e for e in ev if e["event"] == kind)

    check(first("finish")["status"] == r["status"], key)
    for e in ev:
        if e["event"] == "act":
            check(
                e["epoch"]
                == sum(k["event"] == "interrupt" and k["ms"] <= e["ms"] for k in ev),
                key,
            )
    return r, first


def timing(data):
    rows = []
    check(len(data) == 144, "pair count")
    for case in CASES:
        for seed in range(1001, 1013):
            row = {
                "case": case,
                "seed": seed,
                "first": "serial"
                if (seed - 1001 + CASES.index(case)) % 2
                else "stream",
            }
            for mode in ("stream", "serial"):
                key = f"{case}-{seed}-{mode}"
                r, first = events(data[key], key)
                check(
                    (r["case"], r["seed"], r["serial"], r["backend"], r["fast"])
                    == (case, seed, mode == "serial", "bailian", False),
                    key,
                )
                t = first("motion")["ms"]
                check(abs(t - first("goal")["ms"] - r["motion_ms"]) < 0.0011, key)
                check((t < first("eos")["ms"]) == r["early"], key)
                check(
                    (first("act")["ms"] < first("eos")["ms"]) == r["dispatch_early"],
                    key,
                )
                if mode == "serial":
                    check(not r["dispatch_early"], key)
                for k in (
                    "passed",
                    "motion_ms",
                    "early",
                    "dispatch_early",
                    "elapsed_ms",
                    "requests",
                ):
                    row[mode + "_" + k] = r[k]
            row["saved_ms"] = round(
                row["serial_motion_ms"] - row["stream_motion_ms"], 3
            )
            rows.append(row)
    print(
        "Motion",
        [
            (k, median(r[k] for r in rows))
            for k in ("stream_motion_ms", "serial_motion_ms", "saved_ms")
        ],
    )
    print("Earlier pairs", sum(r["saved_ms"] > 0 for r in rows), "of", len(rows))
    for mode in ("stream", "serial"):
        print(
            mode,
            {
                k: sum(r[mode + "_" + k] for r in rows)
                for k in ("passed", "early", "dispatch_early", "requests")
            },
        )
    return rows


def voice(groups):
    rows = []
    for name in ("noise", "adaptive", "extra"):
        group = groups[name]
        check(len(group) == 15, name)
        for snr in ("clean", "20", "5"):
            subset = []
            for command, goal in SPEECH.items():
                key = f"{command}-{snr}"
                d = group[key]
                if name == "adaptive":
                    check(
                        d["input_sha256"] == groups["noise"][key]["input_sha256"], key
                    )
                r, first = events(d, key)
                check(
                    r["backend"] == "local"
                    and r["seed"] == 604
                    and r["expected"] == goal,
                    key,
                )
                check(
                    first("cue")["ms"] <= first("onset")["ms"] <= first("final")["ms"],
                    key,
                )
                check(
                    not any(
                        e["event"] == "act"
                        and first("onset")["ms"] < e["ms"] < first("final")["ms"]
                        for e in d["events"]
                    ),
                    key,
                )
                check(
                    abs(
                        first("settled")["ms"]
                        - first("interrupt")["ms"]
                        - r["settled_ms"]
                    )
                    < 0.0011,
                    key,
                )
                row = {
                    "group": name,
                    "command": command,
                    "snr": snr,
                    "onsets": sum(e["event"] == "onset" for e in d["events"]),
                }
                for k in (
                    "status",
                    "expected",
                    "destination",
                    "passed",
                    "contact",
                    "hold_ms",
                    "settled_ms",
                    "redirect_motion_ms",
                ):
                    row[k] = r[k]
                row["input_sha256"] = d["input_sha256"]
                rows.append(row)
                subset.append(row)
            print(
                name,
                snr,
                sum(r["passed"] for r in subset),
                "/5",
                Counter(r["status"] for r in subset),
            )
    return rows


def libero(groups):
    rows = []
    for condition in ("suites", "suites-b"):
        group = groups[condition]
        check(len(group) == 200, condition)
        for i in range(40):
            task = group[f"{i:02d}-0"]["task"]
            for j in range(5):
                key = f"{i:02d}-{j}"
                r = group[key]
                check(
                    (r["task"], r["index"], r["suite"]) == (task, j, SUITES[i // 10]),
                    key,
                )
                check(
                    all(
                        r[k] == groups["suites"][key][k]
                        for k in ("initial_sha256", "task", "index")
                    ),
                    key,
                )
                check(
                    r["success"]
                    == (r["hit"] is not None)
                    == (r["outcome"] == "success"),
                    key,
                )
                check(not r["stable"] or r["success"], key)
                check(
                    0 <= r["steps"] <= 550
                    and (not r["success"] or 0 < r["hit"] <= r["steps"]),
                    key,
                )
                row = {
                    "protocol": "names" if condition == "suites" else "menu",
                    "id": key,
                    **r,
                }
                for k in ("plan", "lifts_mm"):
                    row[k] = json.dumps(r[k], separators=(",", ":"))
                rows.append(row)
        check(len({r["task"] for r in group.values()}) == 40, "distinct tasks")
        print(
            condition,
            "success",
            sum(r["success"] for r in group.values()),
            "stable",
            sum(r["stable"] for r in group.values()),
            "steps>0",
            sum(r["steps"] > 0 for r in group.values()),
        )
        print(
            [
                sum(r["success"] for r in group.values() if r["suite"] == suite)
                for suite in SUITES
            ]
        )
    return rows


def local(groups):
    arms = []
    data = groups["manipulation"]
    check(len(data) == 80, "arm count")
    for kind in ("sort", "handles"):
        for seed in range(1600, 1640):
            r = data[f"{kind}-{seed}"]
            check((r["seed"], r["kind"]) == (seed, kind), kind)
            if kind == "sort":
                expected = (
                    max(r["red_mm"], r["green_mm"]) < 20 and r["min_lift_mm"] > 70
                )
            else:
                expected = r["last_ten"] == "1111111111"
            check(expected == r["passed"], kind)
            arms.append(r)
        print(kind, sum(v["passed"] for v in arms if v["kind"] == kind))
    rows = []
    data = groups["dynamics"]
    check(len(data) == 120, "dynamics count")
    for mode in ("rover", "quad", "humanoid"):
        for seed in range(1800, 1820):
            key = f"{mode}-{seed}"
            for correct in (False, True):
                r = data[key + "-" + str(int(correct))]
                check(
                    (r["seed"], r["case"], r["correct"]) == (seed, mode, correct), key
                )
                check(
                    all(data[key + "-0"][k] == r[k] for k in ("goal", "change_s")), key
                )
                threshold = 0.035 if mode == "humanoid" else 0.10
                check(
                    r["passed"]
                    == (r["max_final_m"] < threshold and not r.get("contact", False)),
                    key,
                )
                rows.append({k: v for k, v in r.items() if k not in ("path", "goal")})
        print(
            mode,
            [
                sum(
                    r["passed"] for r in rows if r["case"] == mode and r["correct"] == c
                )
                for c in (False, True)
            ],
        )
    return arms, rows


def reports(groups):
    check(set(groups) == set(GROUPS), "incorrect groups")
    arms, dynamics = local(groups)
    return {
        "panda_pairs": timing(groups["pairs"]),
        "libero": libero(groups),
        "speech": voice(groups),
        "manipulation": arms,
        "retarget": dynamics,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--collect", type=Path)
    p.add_argument("--data", type=Path, default=ROOT / "reports" / "extended")
    p.add_argument("--export-plans", type=Path)
    args = p.parse_args()
    archive = args.data / "episodes.json.gz"
    if args.collect:
        data = {
            k: {
                f.stem: json.loads(f.read_text())
                for f in sorted((args.collect / k).glob("*.json"))
            }
            for k in GROUPS
        }
    else:
        data = json.loads(gzip.decompress(archive.read_bytes()))
    tables = reports(data)
    if args.collect:
        args.data.mkdir(exist_ok=True, parents=True)
        archive.write_bytes(
            gzip.compress(
                json.dumps(data, separators=(",", ":"), allow_nan=False).encode(),
                mtime=0,
            )
        )
    for name, rows in tables.items():
        f = args.data / (name + ".csv")
        output = io.StringIO()
        writer = csv.DictWriter(
            output,
            fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)
        if args.collect:
            f.write_text(output.getvalue())
        check(output.getvalue() == f.read_text(), name)
    if args.export_plans:
        for key, folder in (("suites", "plans"), ("suites-b", "menu")):
            root = args.export_plans / folder
            root.mkdir(parents=True, exist_ok=False)
            for i, r in data[key].items():
                record = {
                    k: r[k]
                    for k in (
                        "suite",
                        "task",
                        "index",
                        "initial_sha256",
                        "plan",
                        "status",
                        "ms",
                    )
                }
                (root / (i + ".json")).write_text(json.dumps(record))


if __name__ == "__main__":
    main()
