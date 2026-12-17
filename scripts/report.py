"""Write an allow-listed CSV for completed Bailian episodes to stdout."""

import argparse
import csv
import json
from pathlib import Path
import sys


def summarize(path):
    with (path / "result.json").open() as fh:
        result = json.load(fh)
    if result["backend"] != "bailian":
        raise ValueError("Expected Bailian episode")
    events = [
        json.loads(line) for line in (path / "robot.jsonl").read_text().splitlines()
    ]
    requests = [
        e["usage"]
        for e in events
        if e["event"] in {"action", "check", "invalid_action", "invalid_check"}
    ]
    if len(requests) != result["requests"]:
        raise ValueError("Incomplete request log. Reconcile with local ledger.")
    pin = sum(r["prompt_tokens"] for r in requests)
    pout = sum(r["completion_tokens"] for r in requests)

    def when(name):
        return next((e["sim_s"] for e in events if e["event"] == name), None)

    interrupt, cancel = when("interrupt"), when("cancel")
    switched = result["scenario"] == "transfer" or (
        interrupt is not None and cancel is not None and interrupt <= cancel
    )
    actions = [json.loads(e["command"]) for e in events if e["event"] == "action"]
    return dict(
        run=path.name,
        origin=result["start"],
        seed=result["seed"],
        scenario=result["scenario"],
        memory=result["memory"],
        origin_read=result["origin_read"],
        final_verb=actions[-1]["verb"] if actions else None,
        final_pad=actions[-1].get("pad") if actions else None,
        status=result["status"],
        passed=switched and result["passed"],
        first_pass=switched and result.get("first_pass", result["passed"]),
        recovered=result.get("recovered", False),
        denied_pad=result.get("denied_pad"),
        placed=result["placed"],
        held=result["holding"],
        error_mm=result["error_mm"] if result["placed"] else None,
        interrupt_sim_s=interrupt,
        cancel_sim_s=cancel,
        requests=len(requests),
        input_tokens=pin,
        output_tokens=pout,
        peak_cny=f"{(2 * pin + 8 * pout) / 1e6:.6f}",
        wall_s=result["wall_s"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Batch directory containing session folders"
    )
    root = parser.parse_args().folder
    paths = sorted(p.parent for p in root.glob("*/robot.jsonl"))
    if not paths:
        parser.error("No sessions found")
    rows = [summarize(p) for p in paths]
    writer = csv.DictWriter(sys.stdout, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)


if __name__ == "__main__":
    main()
