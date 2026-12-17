"""Offline workload estimator for this specific 768 x 288 observation layout."""

import asyncio
from contextlib import redirect_stdout
import csv
import io
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from tokenizers import Tokenizer
from embodied.__main__ import arguments, episode
from embodied.policy import LocalPolicy
from embodied.world import W, H
from paired import CASES


def image_cost(w, h):
    # DeepSeek V4.1 calculator, small-image range only. No low-detail override.
    scale = max(1, math.sqrt(544 * 544 / (w * h)))
    cost = math.ceil(int(h * scale) / 42) * (math.ceil(int(w * scale) / 42) + 1) + 2
    if cost > 1024:
        raise ValueError("image exceeds the small-image regime")
    return cost


class Count(LocalPolicy):
    def __init__(self, tokenizer):
        self.tokenizer = tokenizer
        self.text = self.images = self.act = self.check = 0

    def count(self, messages):
        for m in messages:
            self.text += 8  # approximate chat framing
            content = m["content"]
            parts = (
                content
                if isinstance(content, list)
                else [{"type": "text", "text": content}]
            )
            for part in parts:
                if part["type"] == "image_url":
                    self.images += 1
                else:
                    self.text += len(
                        self.tokenizer.encode(
                            part["text"], add_special_tokens=False
                        ).ids
                    )

    async def stream_fast_action(self, messages):
        self.act += 1
        self.count(messages)
        async for chunk in super().stream_fast_action(messages):
            yield chunk

    async def reflect_low_thinking(self, messages):
        self.check += 1
        self.count(messages)
        return await super().reflect_low_thinking(messages)


async def main():
    with ZipFile(".deps/tok.zip") as z:
        tokenizer = Tokenizer.from_buffer(
            z.read("deepseek_v4_tokenizer/tokenizer.json")
        )
    print("Image tokens", image_cost(2 * W, H))
    rows = []
    for reflect in [True, False]:
        for scenario, mode in CASES:
            counter = Count(tokenizer)
            with (
                TemporaryDirectory(dir=".deps") as temp,
                redirect_stdout(io.StringIO()),
            ):
                args = arguments(
                    ["--out", temp, "--scenario", scenario, "--memory", mode]
                )
                args.no_reflect = not reflect
                result, _ = await episode(args, counter)
                assert result["passed"]
            count = counter.images * image_cost(2 * W, H) + counter.text
            # Expected output assumptions, including hidden reasoning. No cache discount.
            ordinary = 32 * counter.act + 256 * counter.check
            heavy = 128 * counter.act + 1024 * counter.check
            row = dict(
                scenario=scenario,
                memory=mode,
                reflect=reflect,
                fast=counter.act,
                slow=counter.check,
                images=counter.images,
                input_est=count,
                output_est=ordinary,
                offpeak_cny=round((count + ordinary * 4) / 1e6, 6),
                peak_cny=round((count * 2 + ordinary * 8) / 1e6, 6),
                peak_heavy_cny=round((count * 2 + heavy * 8) / 1e6, 6),
            )
            print(*row.values())
            rows.append(row)
        print(
            "36 runs",
            *[
                round(sum(r[k] * 6 for r in rows[-6:]), 4)
                for k in ("offpeak_cny", "peak_cny", "peak_heavy_cny")
            ],
        )
        print("Requests", sum((r["fast"] + r["slow"]) * 6 for r in rows[-6:]))
    with Path("reports/budget.csv").open("w") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    asyncio.run(main())
