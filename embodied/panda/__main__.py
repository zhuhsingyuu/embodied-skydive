import argparse
import asyncio
import json
from pathlib import Path

from ..stream.speech import MODEL
from .session import episode

CASES = [
    "stack",
    "free",
    "switch",
    "return",
    "search",
    "stop",
    "shift",
    "block",
    "clear",
    "dual",
    "dual_high",
    "dual_stop",
]


def parse(argv=None):
    p = argparse.ArgumentParser(
        description="Interactive Panda simulation with streaming skills"
    )
    p.add_argument("--case", choices=CASES, default="stack")
    p.add_argument("--seed", type=int, default=320)
    p.add_argument("--backend", choices=["local", "bailian"], default="local")
    p.add_argument("--max-requests", type=int, default=16)
    p.add_argument("--watch-hz", type=float, default=0.5)
    p.add_argument("--timeout", type=float, default=60)
    p.add_argument(
        "--image-only",
        action="store_true",
        help="free trial without RGB-D side verification",
    )
    p.add_argument(
        "--raw-history",
        action="store_true",
        help="include camera outages in the candidate set",
    )
    p.add_argument(
        "--front-only",
        action="store_true",
        help="Disable overhead and side-view RGB-D fallback",
    )
    p.add_argument(
        "--visual-handles",
        action="store_true",
        help="Locate both pot handles by calibrated overhead RGB-D",
    )
    p.add_argument("--serial", action="store_true")
    p.add_argument("--fast", action="store_true")
    p.add_argument("--record", type=Path)
    p.add_argument("--out", type=Path)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--interactive", action="store_true")
    group.add_argument("--wav", type=Path, dest="source")
    for source in ("mic", "pcm"):
        group.add_argument(
            "--" + source, action="store_const", const=source, dest="source"
        )
    p.add_argument(
        "--fixed-threshold",
        action="store_true",
        help="Keep a fixed energy threshold after speech ends",
    )
    p.add_argument("--threshold", type=float, default=450)
    p.add_argument("--asr-model", type=Path, default=MODEL)
    p.add_argument("--cue", action="store_true")
    p.add_argument("--listen", action="store_true")
    p.add_argument("--expect", choices=["left", "right", "stack", "return", "stopped"])
    a = p.parse_args(argv)
    if a.visual_handles and (not a.case.startswith("dual") or a.front_only):
        p.error("visual handles require dual arms and the overhead camera")
    if a.fast and (a.backend == "bailian" or a.source or a.interactive):
        p.error("fast is only for local smoke tests")
    if (a.source or a.interactive) and a.case not in ("stack", "dual", "dual_high"):
        p.error("external inputs require stack or dual")
    if a.case.startswith("dual") and (a.listen or a.expect not in (None, "stopped")):
        p.error("dual supports stop-only external control")
    if (
        a.listen
        and not a.source
        or a.cue
        and (not isinstance(a.source, Path) or a.listen)
    ):
        p.error("listen needs audio and cue needs a WAV interruption")
    if a.expect and not (a.source or a.interactive):
        p.error("expect requires interactive input or audio")
    if not (
        0 <= a.watch_hz <= 2
        and 1 <= a.max_requests <= 100
        and 0 < a.timeout <= 300
        and 0 < a.threshold < 32768
    ):
        p.error("invalid session limits")
    for file in (a.record, a.out):
        if file:
            if file.exists():
                p.error(f"{file} exists, choose a new path")
            file.parent.mkdir(parents=True, exist_ok=True)
    if a.record and (a.record == a.out or a.record.suffix != ".mp4"):
        p.error("record needs a distinct MP4 path")
    return a


def main():
    args = parse()
    row, events = asyncio.run(episode(args))
    if args.out:
        args.out.write_text(json.dumps({"result": row, "events": events}, indent=2))
    print(json.dumps(row, indent=2))
    return row["passed"] is not False and row["status"] in (
        "done",
        "stopped",
        "blocked",
        "ask",
    )


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
