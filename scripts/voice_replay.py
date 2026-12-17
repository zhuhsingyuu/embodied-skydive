"""Record a local Panda run and place a synthetic speech cue on the simulation clock."""

import argparse
import json
import subprocess
from pathlib import Path

import imageio_ffmpeg


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("wav", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument(
        "--expect", choices=("return", "left", "right", "stopped"), default="return"
    )
    args = p.parse_args()
    target = args.out
    silent = target.with_suffix(".silent.mp4")
    log = target.with_suffix(".json")
    if target.suffix != ".mp4" or any(f.exists() for f in (target, log, silent)):
        p.error("Choose a new .mp4 file name")
    subprocess.run(
        [
            "./run.sh",
            "panda",
            "--seed",
            "604",
            "--case",
            "stack",
            "--wav",
            str(args.wav),
            "--cue",
            "--expect",
            args.expect,
            "--record",
            str(silent),
            "--out",
            str(log),
        ],
        check=True,
    )
    data = json.loads(log.read_text())
    tick = next(e["tick"] for e in data["events"] if e["event"] == "cue")
    # The camera records every other tick at 20 control ticks per simulated second.
    subprocess.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-nostdin",
            "-loglevel",
            "error",
            "-n",
            "-i",
            str(silent),
            "-itsoffset",
            str(tick / 20),
            "-i",
            str(args.wav),
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
    )
    print(f"Audio at {tick / 20:.2f} simulation seconds")


if __name__ == "__main__":
    main()
