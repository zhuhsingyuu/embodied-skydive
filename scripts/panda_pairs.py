"""Run matched, order-balanced timing trials on simulated Panda arms."""

import argparse
import json
import subprocess
from pathlib import Path

CASES = ("stack", "return", "clear", "shift", "free", "dual")
SEEDS = range(1001, 1013)


def schedule():
    for i, seed in enumerate(SEEDS):
        for j, case in enumerate(CASES):
            yield seed, case, (i + j) % 2 == 1


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--backend", choices=["local", "bailian"], default="local")
    p.add_argument("--lane", type=int, default=0)
    p.add_argument("--lanes", type=int, default=1)
    a = p.parse_args()
    if not 0 <= a.lane < a.lanes:
        p.error("lane must be in range(lanes)")
    a.out.mkdir(parents=True, exist_ok=True)
    for i, (seed, case, first) in enumerate(schedule()):
        if i % a.lanes != a.lane:
            continue
        for serial in (first, not first):
            name = f"{case}-{seed}-{'serial' if serial else 'stream'}"
            path = a.out / (name + ".json")
            cmd = [
                "./run.sh",
                "panda",
                "--seed",
                str(seed),
                "--case",
                case,
                "--out",
                str(path),
                "--backend",
                a.backend,
            ]
            if serial:
                cmd.append("--serial")
            if path.exists():
                raise FileExistsError(path)
            proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, check=False)
            if proc.returncode not in (0, 1) or not path.is_file():
                raise RuntimeError(f"Inspect {name}")
            row = json.loads(path.read_text())["result"]
            print(
                name,
                row["status"],
                row["passed"],
                row["motion_ms"],
                row["requests"],
                flush=True,
            )
            if row["status"] == "rejected" and row["motion_ms"] is None:
                raise RuntimeError("Check API or planning before continuing")


if __name__ == "__main__":
    main()
