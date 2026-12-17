"""Run six matched conditions per start and seed. Defaults to offline regression."""

import argparse
import asyncio
import csv
import json
from pathlib import Path
from datetime import datetime

from embodied.__main__ import arguments, episode

CASES = [
    ("transfer", "real"),
    ("sham", "real"),
    ("return", "real"),
    ("return", "off"),
    ("return", "placebo"),
    ("blocked", "real"),
]


async def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=["local", "bailian"], default="local")
    parser.add_argument("--record", action="store_true")
    config = parser.parse_args()
    if config.backend == "bailian":
        print(
            "36 paid episodes. Sending synthetic images and task text to Aliyun Beijing."
        )
    out = Path("runs") / datetime.now().strftime("paired-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    rows = []
    for origin in ["A", "B"]:
        for seed in [7, 19, 41]:
            for case, mem in CASES:
                args = arguments(
                    [
                        "--backend",
                        config.backend,
                        "--max-requests",
                        "8",
                        *(["--record"] if config.record else []),
                        "--out",
                        str(out),
                        "--scenario",
                        case,
                        "--start",
                        origin,
                        "--seed",
                        str(seed),
                        "--memory",
                        mem,
                    ]
                )
                try:
                    report, path = await episode(args)
                    events = [
                        json.loads(line)
                        for line in (path / "robot.jsonl").read_text().splitlines()
                    ]
                    interrupted = next(
                        (e["sim_s"] for e in events if e["event"] == "interrupt"), None
                    )
                    cancel = next(
                        (e["sim_s"] for e in events if e["event"] == "cancel"), None
                    )
                    run = dict(
                        run=path.name,
                        status=report["status"],
                        passed=report["passed"],
                        placed=report["placed"],
                        held=report["holding"],
                        error_mm=report["error_mm"] if report["placed"] else None,
                        interrupt_sim_s=interrupted,
                        cancel_sim_s=cancel,
                    )
                    if case != "transfer" and (interrupted is None or cancel is None):
                        run["passed"] = False
                except Exception as exc:
                    run = dict(run="", status=type(exc).__name__, passed=False)
                    print("ERROR", type(exc).__name__)
                    if config.backend == "bailian":
                        raise SystemExit(
                            "Batch stopped on error. Inspect the episode and budget before restarting."
                        ) from None
                rows.append(
                    dict(
                        backend=config.backend,
                        origin=origin,
                        seed=seed,
                        scenario=case,
                        memory=mem,
                        **run,
                    )
                )
    with (out / "results.csv").open("w") as f:
        table = csv.DictWriter(
            f,
            lineterminator="\n",
            fieldnames=list(dict.fromkeys(k for r in rows for k in r)),
        )
        table.writeheader()
        table.writerows(rows)
    print(out)
    for c, m in CASES:
        group = [r for r in rows if r["scenario"] == c and r["memory"] == m]
        print(
            c,
            m,
            len(group),
            "expected",
            sum(r["passed"] for r in group),
            "placed",
            sum(bool(r.get("placed")) for r in group),
            "asked",
            sum(r["status"] == "ask" for r in group),
        )
    return int(not all(r["passed"] for r in rows))


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run()))
