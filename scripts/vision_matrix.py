"""Re-run 24 physical image-only cases. Online mode must be requested explicitly."""

import argparse
import asyncio
import csv
from datetime import datetime
from itertools import product
from pathlib import Path

from embodied.__main__ import arguments, episode
from scripts.report import summarize

CASES = [
    ("return", "real"),
    ("blocked", "real"),
    ("return", "placebo"),
    ("return", "off"),
]


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paid", action="store_true", help="Send simulated images to Bailian Beijing"
    )
    parser.add_argument("--record", action="store_true")
    args = parser.parse_args()
    if not args.paid:
        print("Dry run. 24 trials, max 6 requests each. Use --paid to send requests.")
        return 0
    out = Path("runs") / datetime.now().strftime("vision-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    passed = 0
    with (out / "results.csv").open("x") as f:
        writer = None
        for start, seed, (case, memory) in product("AB", (7, 19, 41), CASES):
            argv = [
                "--backend",
                "bailian",
                "--evidence",
                "image",
                "--no-reflect",
                "--max-requests",
                "6",
                "--out",
                str(out),
                "--start",
                start,
                "--seed",
                str(seed),
                "--scenario",
                case,
                "--memory",
                memory,
            ]
            if args.record:
                argv.append("--record")
            _, path = await episode(arguments(argv))
            row = summarize(path)
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            passed += int(row["passed"])
    print(f"{passed}/24 passed")
    return int(passed != 24)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
