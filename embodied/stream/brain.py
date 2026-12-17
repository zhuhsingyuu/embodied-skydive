"""Temporal windows for a stateless vision API and a bounded visual search tool."""

import asyncio
import io
import json
from collections import deque

import httpx
from PIL import Image, ImageDraw
from skydive_agent.types import ScreenFrame

from ..bailian import Bailian
from ..runtime import read_origin


class Camera:
    def __init__(self, table, fps):
        self.table = table
        self.fps = fps
        self.seq = 0
        self.frames = deque(maxlen=60 * fps)
        self.next_at = table.d.time

    def tick(self):
        if self.table.d.time + 1e-7 < self.next_at:
            return None
        self.next_at += 1 / self.fps
        self.seq += 1
        frame = self.table.frame(self.seq)
        self.frames.append(frame)
        return self.table.last_view

    def window(self, after=0):
        stride = max(1, self.fps // 4)
        return [
            self.frames[-1 - i]
            for i in (2 * stride, stride, 0)
            if i < len(self.frames) and self.frames[-1 - i].seq > after
        ]

    def index(self):
        # Time subsampling only. No event labels, seed, or privileged object state.
        frames = list(self.frames)
        return {
            f.seq: f
            for f in (frames[round(i * (len(frames) - 1) / 8)] for i in range(9))
        }


def contact_sheet(index):
    im = Image.new("RGB", (3 * 240, 3 * 208), "#101820")
    draw = ImageDraw.Draw(im)
    for i, (seq, frame) in enumerate(index.items()):
        x, y = (i % 3) * 240, (i // 3) * 208
        with Image.open(io.BytesIO(frame.jpeg_bytes)) as pair:
            im.paste(pair.crop((0, 0, 384, 288)).resize((240, 180)), (x, y))
        draw.text((x + 5, y + 182), f"seq={seq}", fill="white", font_size=18)
    data = io.BytesIO()
    im.save(data, "JPEG", quality=90)
    return ScreenFrame(data.getvalue(), *im.size)


def message(task, frames):
    content = [{"type": "text", "text": task}]
    content.extend(
        {"type": "image_url", "image_url": {"url": f.data_url()}} for f in frames
    )
    return [{"role": "user", "content": content}]


PLAN = """Simulated gripper. The current views show the same red cube, oldest to newest.
Each image has a top panel on the left and an oblique panel on the right.
A is left, B right, C back. Blue books obstruct pads. Output only newline-delimited
JSON, one complete command per line, no brackets or markdown. If destination
blocked or evidence insufficient output only {"verb":"ask"}. Otherwise
if holding=false first print {"verb":"pick"} followed by a newline.
Then print {"verb":"place","pad":"C"} replacing C with the requested pad.
If holding=true only print the place line.
"""


class Brain:
    def __init__(self, backend, limit):
        self.remote = backend == "bailian"
        self.limit = limit
        self.requests = 0
        self.client = (
            httpx.AsyncClient(timeout=20, trust_env=False) if self.remote else None
        )

    async def close(self):
        if self.client:
            await self.client.aclose()

    async def generate(self, prompt, frames, offline):
        if self.remote:
            if self.requests >= self.limit:
                raise RuntimeError("session request ceiling")
            self.requests += 1
            # One usage / latency record per stream, shared connection pool and budget.
            api = Bailian(client=self.client, max_requests=1)
            async for part in api.stream_fast_action(message(prompt, frames)):
                yield part
        else:
            for line in offline():
                s = json.dumps(line, separators=(",", ":"))
                yield s[:6]
                await asyncio.sleep(0)
                yield s[6:] + "\n"
                await asyncio.sleep(0.025)

    def plan(self, table, goal, held, frames, index, past):
        if index:
            prompt = """A human requests a return. Search this time-ordered archive.
Choose a frame with the cube resting on its ORIGINAL side pad before it moved.
Call the retrieval tool with exactly {"verb":"recall","seq":1} replacing 1
with the chosen numeric seq label. If uncertain output {"verb":"ask"}.
Available labels: """ + str(list(index))
            frames = [contact_sheet(index)]
        else:
            prompt = PLAN + "holding=" + json.dumps(held)
            if past:
                prompt += ". Return to original pad. Last image is the retrieved PAST observation. Read A or B from the red cube there. Ignore the current cube position."
                frames = frames + [past]
            else:
                prompt += ". Destination " + goal

        def rules():
            if index:
                for n, frame in index.items():
                    if read_origin(frame, table):
                        return [{"verb": "recall", "seq": n}]
                return [{"verb": "ask"}]
            target = read_origin(past, table) if past else goal
            if not target:
                return [{"verb": "ask"}]
            return ([] if held else [{"verb": "pick"}]) + [
                {"verb": "place", "pad": target}
            ]

        return self.generate(prompt, frames, rules)

    async def watch(self, frames, goal):
        prompt = f"""Monitor pad {goal} in the latest frame (last of the chronological
images). Left panel is overhead. A left, B right, C back. Only if a BLUE BOOK
covers that pad return HOLD. Ignore fingers and red cube. Otherwise return CLEAR.
One word only."""
        result = "".join(
            [part async for part in self.generate(prompt, frames, None)]
        ).strip()
        if result not in ("HOLD", "CLEAR"):
            raise ValueError("invalid watcher response")
        return result
