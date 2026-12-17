"""Use one budgeted DeepSeek request per official LIBERO scene, outside the simulator."""

import argparse
import asyncio
import json
import time
from pathlib import Path

from skydive_agent.types import ScreenFrame

from embodied.stream.brain import Brain

PROMPT = """Plan for a simulated tabletop Panda, in a maximum of 4 actions.
Return ONLY a JSON array of arrays without markdown. Each step uses EXACT
names from the given inventory. Format ["place","object","destination"],
["push","plate","destination"], ["open","drawer_region"], ["close","drawer_region"],
["close","microwave_heating_region"], or ["turn","stove_cook_region"].
Use the actual object or region identifiers instead of these placeholders.
Use a separate step for each item. Use contain_region for baskets, cook_region
for a stove, top_side for a cabinet top. Put a bowl on plate using the plate object.
For an already open drawer skip opening. Axis y goes right, x goes away
from camera, z goes up. Coordinates are in meters. Return [] if uncertain.
"""


def menu(data):
    # Scene-specific action space with no access to the BDDL goal or the task ID.
    points = data["points"]
    items = [
        k for k in points if k.endswith(("_1", "_2")) and not k.startswith("basket")
    ]
    places = [
        k
        for k in points
        if k.endswith(("_region", "_side"))
        or k.startswith(("plate", "akita_black_bowl"))
    ]
    actions = []
    for target in places:
        if (
            target.endswith(
                ("middle_region", "top_region", "bottom_region", "heating_region")
            )
            and "rack" not in target
        ):
            actions.extend(
                [
                    [verb, target]
                    for verb in ("open", "close")
                    if verb == "close" or "microwave" not in target
                ]
            )
        if target.endswith("cook_region"):
            actions.append(["turn", target])
        if target.endswith("stove_front_region") and "plate_1" in points:
            actions.append(["push", "plate_1", target])
        for obj in items:
            if obj != target and not obj.startswith("plate_"):
                actions.append(["place", obj, target])
    return actions


def menu_prompt(data, actions):
    return (
        """Choose the shortest ordered list of actions to achieve the requested task, at most four.
Reply only with JSON {"steps":[integers]}. For example {"steps":[2]} selects action 2.
Select one action per object plus any explicitly requested open/close/turn operations.
Object coordinates are in metres, positive y goes right, positive z up. top_side means on top;
top_region means inside top drawer. Use cook_region for stove, contain_region for basket.
"""
        + "Task: "
        + data["language"]
        + "\nPositions: "
        + json.dumps(data["points"])
        + "\nAllowed actions:\n"
        + "\n".join(f"{i} {' '.join(step)}" for i, step in enumerate(actions))
    )


def decode(raw, actions):
    data = json.loads(raw)
    if actions is None:
        return data
    if not isinstance(data, dict) or list(data) != ["steps"]:
        raise ValueError()
    ids = data["steps"]
    if not isinstance(ids, list) or any(
        type(i) != int or not 0 <= i < len(actions) for i in ids
    ):
        raise ValueError()
    return [actions[i] for i in ids]


async def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--concurrency", type=int, default=3, choices=range(1, 5))
    p.add_argument("--limit", type=int, default=200)
    p.add_argument("--menu", action="store_true")
    a = p.parse_args()
    a.out.mkdir(exist_ok=True, parents=True)
    slots = asyncio.Semaphore(a.concurrency)
    brain = Brain("bailian", a.limit)

    async def ask(f):
        out = a.out / f.name
        if out.exists():
            raise FileExistsError(out)
        data = json.loads(f.read_text())
        prompt = (
            PROMPT
            + "\nTask: "
            + data["language"]
            + "\nInventory: "
            + json.dumps(data["points"])
        )
        actions = menu(data) if a.menu else None
        if a.menu:
            prompt = menu_prompt(data, actions)
        frame = ScreenFrame(f.with_suffix(".jpg").read_bytes(), 384, 384)
        async with slots:
            t = time.monotonic()
            raw = "".join(
                [part async for part in brain.generate(prompt, [frame], None)]
            )
            elapsed = round((time.monotonic() - t) * 1000, 1)
            try:
                plan = decode(raw, actions)
                if not isinstance(plan, list) or len(plan) > 4:
                    raise ValueError()
                for step in plan:
                    if (
                        not isinstance(step, list)
                        or not step
                        or not all(isinstance(x, str) for x in step)
                    ):
                        raise ValueError()
                    n = {"open": 2, "close": 2, "turn": 2, "place": 3, "push": 3}.get(
                        step[0]
                    )
                    if n != len(step) or not all(x in data["points"] for x in step[1:]):
                        raise ValueError()
                status = "ok" if plan else "abstain"
            except ValueError:
                plan, status = [], "invalid"
            record = {k: data[k] for k in ["suite", "task", "index", "initial_sha256"]}
            record.update(plan=plan, status=status, ms=elapsed)
            out.write_text(json.dumps(record))
            print(f.stem, status, plan, flush=True)

    files = sorted(a.folder.glob("*.json"))[: a.limit]
    if not files:
        raise ValueError("no scenes")
    try:
        await ask(files[0])
        await asyncio.gather(*(ask(f) for f in files[1:]))
    finally:
        await brain.close()


if __name__ == "__main__":
    asyncio.run(main())
