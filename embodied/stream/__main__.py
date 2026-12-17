import argparse
import asyncio
import json
from pathlib import Path

from .metrics import matrix, measure
from .session import episode
from .speech import MODEL


def parse(argv=None):
    p = argparse.ArgumentParser(description="Continuous simulated tabletop control")
    p.add_argument("--backend", choices=["local", "bailian"], default="local")
    p.add_argument(
        "--case",
        choices=["transfer", "return", "switch", "stop", "obstacle", "clear"],
        default="transfer",
    )
    p.add_argument("--start", choices=["A", "B"], default="A")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument(
        "--fast", action="store_true", help="unpaced physics for smoke tests only"
    )
    p.add_argument("--fps", type=int, default=15, choices=range(1, 31))
    p.add_argument("--watch-hz", type=float, default=1.0)
    p.add_argument("--max-requests", type=int, default=16)
    p.add_argument(
        "--serial", action="store_true", help="defer dispatch to end of stream"
    )
    p.add_argument("--timeout", type=float, default=45)
    p.add_argument("--out", type=Path)
    p.add_argument(
        "--matrix", type=int, help="paired runs per case, writes rows and summary"
    )
    src = p.add_mutually_exclusive_group()
    src.add_argument("--mic", dest="source", action="store_const", const="mic")
    src.add_argument("--pcm", dest="source", action="store_const", const="pcm")
    src.add_argument("--interactive", action="store_true")
    src.add_argument("--wav", dest="source", type=Path)
    p.add_argument(
        "--threshold", type=float, default=450, help="interrupt above RMS in PCM units"
    )
    p.add_argument("--asr-model", type=Path, default=MODEL)
    p.add_argument(
        "--cue", action="store_true", help="start replay in the middle of transport"
    )
    p.add_argument(
        "--listen", action="store_true", help="wait for speech before moving"
    )
    p.add_argument("--expect", choices=["stop", "A", "B", "C"])
    args = p.parse_args(argv)
    if not (
        0 <= args.watch_hz <= 4
        and 1 <= args.max_requests <= 100
        and 0 < args.timeout <= 300
        and 0 < args.threshold <= 32768
    ):
        p.error("invalid monitor rate, request limit, timeout or threshold")
    if (args.source or args.interactive) and (
        args.fast or args.case != "transfer" or args.matrix
    ):
        p.error("voice needs real time and a single transfer episode")
    if not args.source and (
        args.listen or args.cue or (args.expect and not args.interactive)
    ):
        p.error("specify a speech source")
    if args.cue and (args.listen or not isinstance(args.source, Path)):
        p.error("--cue is for WAV interruption trials")
    if args.matrix is not None and (
        not args.out
        or not 1 <= args.matrix <= 50
        or args.backend == "bailian"
        and args.fast
    ):
        p.error(
            "matrix requires --out directory and 1..50 repetitions, real time for API"
        )
    return args


async def main():
    args = parse()
    if args.matrix:
        return await matrix(args, episode)
    row, events = await episode(args)
    row.update(measure(events))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps({"result": row, "events": events}, indent=2))
    print(json.dumps(row, indent=2))
    return row["passed"] is not False and row["status"] in (
        "done",
        "stopped",
        "blocked",
        "ask",
    )


if __name__ == "__main__":
    raise SystemExit(0 if asyncio.run(main()) else 1)
