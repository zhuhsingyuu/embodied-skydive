"""Counterfactual action probes. No candidate command is sent to an actuator."""

import argparse
import asyncio
from contextlib import redirect_stdout
from copy import deepcopy
import csv
import hashlib
import io
import json
from pathlib import Path
import random
import tempfile

from embodied.__main__ import arguments, episode
from embodied.bailian import Bailian
from embodied.policy import LocalPolicy, parse_robot_action


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:16]


class Capture(LocalPolicy):
    """Collect the first ACT packet after a real mid-motion cancellation."""

    packet = None

    async def stream_fast_action(self, messages):
        if "原位" in messages[-1]["content"][0]["text"]:
            self.packet = deepcopy(messages)
        async for part in super().stream_fast_action(messages):
            yield part


async def capture(seed, start):
    policy = Capture()
    with tempfile.TemporaryDirectory() as out, redirect_stdout(io.StringIO()):
        args = arguments(
            [
                "--scenario",
                "return",
                "--evidence",
                "image",
                "--start",
                start,
                "--seed",
                str(seed),
                "--no-reflect",
                "--out",
                out,
            ]
        )
        result, _ = await episode(args, policy)
        assert result["changed"] and result["holding"]
    packet = policy.packet
    assert packet and len(packet[-1]["content"]) == 3
    assert all("remembered_origin" not in str(turn) for turn in packet[1:])
    return packet


def variants(samples, source):
    """Keep all prefixes, current RGB and current state fixed within a group."""
    base = deepcopy(samples[source])
    base[-1]["content"].pop()
    archives = {key: samples[key][-1]["content"][2] for key in "AB"}
    assert digest(archives["A"]) != digest(archives["B"])
    for mode, target in [
        ("image", "A"),
        ("image", "B"),
        ("state", "A"),
        ("state", "B"),
        ("both", "A"),
        ("both", "B"),
        ("off", None),
        ("placebo", None),
    ]:
        query = deepcopy(base)
        parts = query[-1]["content"]
        if mode in ("both", "state"):
            prefix, packet = parts[0]["text"].split(" ", 1)
            obj = json.loads(packet)
            obj["remembered_origin"] = target
            parts[0]["text"] = prefix + " " + json.dumps(obj, ensure_ascii=False)
        if mode in ("image", "both"):
            parts.append(archives[target])
        if mode == "placebo":
            # The first user turn shows the cube on the unlabeled staging circle.
            parts.append(base[1]["content"][1])
        yield mode, target, query


def classify(action):
    try:
        cmd = parse_robot_action(action)
    except ValueError:
        return "invalid"
    return cmd.args["pad"] if cmd.verb == "place" else cmd.verb


async def run(paid, dest):
    groups = []
    for seed in (7, 19, 41):
        samples = {k: await capture(seed, k) for k in "AB"}
        for source in "AB":
            queries = list(variants(samples, source))
            assert queries[0][2][:-1] == queries[1][2][:-1]
            assert (
                queries[0][2][-1]["content"][:-1] == queries[1][2][-1]["content"][:-1]
            )
            fixed = digest(queries[6][2])
            for mode, target, packet in queries:
                groups.append((seed, source, fixed, mode, target, packet))
    if not paid:
        print("Built 48 matched prompts. Dry run. No inference or output file.")
        return
    random.Random(113).shuffle(groups)
    dest.parent.mkdir(parents=True, exist_ok=True)
    model = Bailian(max_requests=48)
    try:
        with dest.open("x") as f:
            writer = None
            for seed, source, fixed, mode, target, packet in groups:
                action = "".join([d async for d in model.stream_fast_action(packet)])
                answer = classify(action)
                usage = model.last_usage
                pin, pout = usage["prompt_tokens"], usage["completion_tokens"]
                row = dict(
                    seed=seed,
                    current_from=source,
                    fixed_digest=fixed,
                    evidence=mode,
                    shown_origin=target,
                    expected=target or "ask",
                    answer=answer,
                    correct=answer == (target or "ask"),
                    input_tokens=pin,
                    output_tokens=pout,
                    peak_cny=f"{(pin * 2 + pout * 8) / 1e6:.6f}",
                )
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
    finally:
        await model.aclose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paid", action="store_true", help="Send 48 requests to Bailian Beijing"
    )
    parser.add_argument("--out", type=Path, default=Path("runs/probe.csv"))
    opts = parser.parse_args()
    asyncio.run(run(opts.paid, opts.out))
