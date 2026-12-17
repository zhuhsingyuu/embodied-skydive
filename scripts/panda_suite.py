"""Panda controller integration tests. Network access requires --backend bailian."""

import argparse
import json
import subprocess
from pathlib import Path

CASES = (
    "stack",
    "switch",
    "return",
    "stop",
    "shift",
    "block",
    "clear",
    "free",
    "dual",
    "dual_high",
    "dual_stop",
)
SPEECH = {
    "back": "return",
    "stop": "stopped",
    "left": "left",
    "right": "right",
    "long": "right",
    "dual-stop": "stopped",
}


EXTRA = {
    "angle": ("angle-recheck", (811, 814), ["--case", "search"]),
    "new-angle": ("angle-new", range(821, 825), ["--case", "search"]),
    "check-side": (
        "side-recheck",
        (303, 305, 307, 309, *range(601, 609)),
        ["--case", "free"],
    ),
    "new-side": ("side-new", range(701, 713), ["--case", "free"]),
    "dark": ("raw-recall", range(801, 805), ["--case", "search", "--raw-history"]),
    "check-memory": ("memory-recheck", range(801, 805), ["--case", "search"]),
    "new-memory": ("memory-new", range(811, 815), ["--case", "search"]),
}
PARTS = ("601", "602", "603", "604", "visual", "balance", "voice", *EXTRA)


def scenarios(shard, wav_dir):
    if shard in EXTRA:
        group, seeds, options = EXTRA[shard]
        for seed in seeds:
            yield group, seed, list(options)
        return
    if shard == "voice":
        for key, expected in SPEECH.items():
            source = wav_dir / ("stop.wav" if key == "dual-stop" else key + ".wav")
            yield (
                key,
                604,
                [
                    "--wav",
                    str(source),
                    "--cue",
                    "--expect",
                    expected,
                    "--case",
                    "dual" if key == "dual-stop" else "stack",
                ],
            )
    elif shard == "balance":
        for seed in (303, 305, 307, 309):
            yield "free", seed, ["--case", "free"]
    elif shard == "visual":
        for seed in range(605, 609):
            yield "free", seed, ["--case", "free"]
    else:
        seed = int(shard)
        for case in CASES:
            if case == "stack" and seed % 2 == 0:
                yield "serial", seed, ["--serial"]
            yield case, seed, ["--case", case]
            if case == "stack" and seed % 2 != 0:
                yield "serial", seed, ["--serial"]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--backend", choices=["local", "bailian"], default="local")
    p.add_argument(
        "--shard",
        choices=PARTS,
        required=True,
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--wav-dir", type=Path, default=Path(".deps/live/fixtures"))
    p.add_argument("--record", action="store_true")
    a = p.parse_args()
    failed = 0
    for name, seed, flags in scenarios(a.shard, a.wav_dir):
        if a.shard not in ("angle", "new-angle"):
            flags.append("--front-only")
        if name == "free":
            flags.append("--image-only")
        if "--wav" in flags and not Path(flags[flags.index("--wav") + 1]).exists():
            raise FileNotFoundError("Generate the speech fixtures first")
        prefix = a.out / f"{a.shard}-{name}-{seed}"
        path = prefix.with_suffix(".json")
        cmd = [
            "./run.sh",
            "panda",
            "--backend",
            a.backend,
            "--seed",
            str(seed),
            "--out",
            str(path),
            *flags,
        ]
        if a.record:
            cmd += ["--record", str(prefix.with_suffix(".mp4"))]
        result = subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL)
        if not path.is_file() or result.returncode not in (0, 1):
            raise RuntimeError("Panda process failed")
        row = json.loads(path.read_text())["result"]
        print(prefix.name, row["status"], row["passed"], flush=True)
        if row["status"] == "rejected" and not row["motion_ms"]:
            raise RuntimeError(
                "no movement after rejection, inspect the stream before continuing"
            )
        failed += not row["passed"]
    return int(failed > 0)


if __name__ == "__main__":
    raise SystemExit(main())
