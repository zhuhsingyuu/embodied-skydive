"""Read-only estimate for a new batch using completed episodes in a sample directory."""

import argparse
import os
from pathlib import Path
import shutil

GIB = 1024**3
MIB = 1024**2


def episode_sizes(batch):
    sizes = []
    for session in batch.iterdir():
        if session.is_symlink() or not session.is_dir():
            continue
        result = session / "result.json"
        if not result.is_file() or result.is_symlink():
            continue
        total = 0
        for root, _, files in os.walk(session, followlinks=False):
            for name in files:
                path = Path(root) / name
                if path.is_symlink() or not path.is_file():
                    continue
                info = path.stat()
                total += max(info.st_size, getattr(info, "st_blocks", 0) * 512)
        sizes.append(total)
    if not sizes:
        raise ValueError(
            "No completed session directories with result.json in the sample"
        )
    return sizes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample",
        type=Path,
        help="Batch directory containing completed session folders",
    )
    parser.add_argument(
        "--episodes", type=int, help="Number of additional episodes to estimate"
    )
    args = parser.parse_args()
    if (args.sample is None) != (args.episodes is None) or (
        args.episodes is not None and args.episodes < 1
    ):
        parser.error("Pass both --sample DIR and --episodes N with N > 0, or omit both")
    runs = Path(__file__).resolve().parents[1] / "runs"
    disk = shutil.disk_usage(runs if runs.exists() else runs.parent)
    print(
        f"Run volume   {disk.free / GIB:.2f} GiB available of {disk.total / GIB:.2f} GiB"
    )
    if args.sample:
        try:
            sizes = episode_sizes(args.sample)
        except (OSError, ValueError) as err:
            parser.error(str(err))
        estimate = max(sizes) * args.episodes
        print(f"Sample       {len(sizes)} sessions, largest {max(sizes) / MIB:.2f} MiB")
        print(
            f"Projection   {args.episodes} new sessions at that size use {estimate / GIB:.3f} GiB"
        )
        print(
            f"Remaining    {(disk.free - estimate) / GIB:.2f} GiB before other writes"
        )
        print(
            "Estimate only. New assets, longer sessions and other jobs can increase usage."
        )


if __name__ == "__main__":
    main()
