"""Record the local guarded correction directly from the Panda camera stream."""

import asyncio
import base64
import json
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

from embodied.resident.memory import Memory
from embodied.resident.runtime import Resident, TableBridge


class Recorder(TableBridge):
    def __init__(self, folder):
        self.folder = Path(folder)
        self.count = 0

    async def step(self, **msg):
        state = await super().step(**msg)
        if "jpeg" in state and (state["tick"] % 8 == 0 or msg.get("inspect")):
            for _ in range(10 if msg.get("inspect") else 1):
                (self.folder / f"{self.count:04d}.jpg").write_bytes(
                    base64.b64decode(state["jpeg"])
                )
                self.count += 1
        return state


async def demo():
    options = SimpleNamespace(
        backend="local", max_requests=8, diagnostics=True, fast=True, timeout=100
    )
    with tempfile.TemporaryDirectory() as folder:
        memory = Memory(Path(folder))
        agent = Resident(options, memory)
        bridge = Recorder(folder)
        agent.bridge = bridge
        try:
            await bridge.start(
                SimpleNamespace(
                    case="stack",
                    seed=2101,
                    record=None,
                    front_only=False,
                    visual_handles=False,
                )
            )
            agent.scene = 1
            row = await agent.run("left", fault=True)
            row.pop("worker", None)
            print(json.dumps(row), flush=True)
            if row["status"] != "verified" or len(row["attempts"]) != 2:
                raise RuntimeError("did not observe verified repair")
        finally:
            await agent.close()
            memory.close()
        await asyncio.to_thread(encode, folder)


def encode(folder):
    exe = subprocess.check_output(
        [
            ".deps/arms/bin/python",
            "-c",
            "import imageio_ffmpeg as f; print(f.get_ffmpeg_exe())",
        ],
        text=True,
    ).strip()
    Path("runs").mkdir(exist_ok=True)
    subprocess.run(
        [
            exe,
            "-loglevel",
            "error",
            "-y",
            "-framerate",
            "14",
            "-i",
            folder + "/%04d.jpg",
            "-filter_complex",
            "scale=576:-2:flags=lanczos,split[a][b],[a]palettegen=max_colors=80[p],[b][p]paletteuse=dither=bayer:bayer_scale=5",
            "-loop",
            "0",
            "runs/repair.gif",
        ],
        check=True,
    )


if __name__ == "__main__":
    asyncio.run(demo())
