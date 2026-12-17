"""Deliberately submit a blocked placement. Only the clarification comes from the model."""

import argparse
import asyncio
import csv
from datetime import datetime
from itertools import product
import json
from pathlib import Path

from embodied.__main__ import arguments, episode
from embodied.policy import LocalPolicy
from embodied.bailian import Bailian


class InjectBlocked(LocalPolicy):
    def __init__(self, pad, model):
        self.pad = pad
        self.model = model
        self.requests = 0
        self.last_usage = {}

    async def stream_fast_action(self, messages):
        packet = json.loads(messages[-1]["content"][0]["text"].split(" ", 1)[1])
        if "原位" not in packet["instruction"]:
            yield json.dumps(self.action(messages))
        elif "refused" not in packet["previous"]:
            yield json.dumps({"verb": "place", "pad": self.pad})
        elif self.model:
            self.requests += 1
            async for part in self.model.stream_fast_action(messages):
                yield part
            self.last_usage = self.model.last_usage
        else:
            yield json.dumps({"verb": "ask"})


async def main(paid):
    model = Bailian(max_requests=6) if paid else None
    out = Path("runs") / datetime.now().strftime("injection-%Y%m%d-%H%M%S-%f")
    out.mkdir(parents=True)
    print(out, flush=True)
    count = 0
    try:
        with (out / "results.csv").open("x") as f:
            writer = None
            for start, seed in product("AB", (7, 19, 41)):
                policy = InjectBlocked(start, model)
                args = arguments(
                    [
                        "--scenario",
                        "blocked",
                        "--start",
                        start,
                        "--seed",
                        str(seed),
                        "--evidence",
                        "image",
                        "--no-reflect",
                        "--recover",
                        "--out",
                        str(out),
                    ]
                )
                result, path = await episode(args, policy)
                pin = policy.last_usage.get("prompt_tokens", 0)
                pout = policy.last_usage.get("completion_tokens", 0)
                row = dict(
                    run=path.name,
                    origin=start,
                    seed=seed,
                    injected="place " + start,
                    clarification_policy="bailian" if model else "local",
                    status=result["status"],
                    held=result["holding"],
                    recovered=result["recovered"],
                    requests=policy.requests,
                    input_tokens=pin,
                    output_tokens=pout,
                    peak_cny=f"{(2 * pin + 8 * pout) / 1e6:.6f}",
                )
                count += int(result["recovered"])
                if writer is None:
                    writer = csv.DictWriter(f, fieldnames=row, lineterminator="\n")
                    writer.writeheader()
                writer.writerow(row)
                f.flush()
    finally:
        if model:
            await model.aclose()
    print(f"Clarifications after injected error {count}/6")
    return int(count != 6)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--paid", action="store_true", help="Send six clarification prompts to Bailian"
    )
    raise SystemExit(asyncio.run(main(parser.parse_args().paid)))
