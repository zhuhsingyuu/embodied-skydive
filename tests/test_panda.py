import asyncio
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image
from skydive_agent.types import ScreenFrame

from embodied.panda.__main__ import parse
from embodied.panda.policy import Plan
from embodied.panda.session import Session


def camera_frame(seq=0):
    data = io.BytesIO()
    Image.new("RGB", (768, 288), "white").save(data, "JPEG")
    return ScreenFrame(data.getvalue(), 768, 288, seq=seq)


def test_incremental_panda_skills():
    plan = Plan("stack", "open", 1, 0, [])
    for c in '{"skill":"approach"}':
        plan.feed(c)
        assert not plan.pending
    plan.feed('\n{"skill":"grasp"}\n')
    assert list(plan.pending) == ["approach", "grasp"]
    plan.feed('{"skill":"lift"}\n{"skill":"stack"}', final=True)
    assert plan.done and list(plan.pending)[-2:] == ["lift", "stack"]


@pytest.mark.parametrize(
    "bad",
    [
        '{"skill":"stack"}',
        '{"skill":"approach","qpos":[]}',
        '{"skill":"approach","skill":"approach"}',
        '{"skill":"approach"}',
        '{"skill":"align"}',
        '{"skill":"release"}',
        '[{"skill":"approach"}]',
        "x" * 121,
    ],
)
def test_first_skill_cannot_bypass_safety(bad):
    with pytest.raises(ValueError):
        Plan("stack", "open", 1, 0, []).feed(bad, final=True)


def test_recalled_frame_must_come_from_current_index():
    p = Plan("return", "held", 2, 1, [], {0: "first", 42: "other"})
    p.feed('{"skill":"recall","seq":0}', final=True)
    assert p.chosen == 0
    for wrong in [1, True, "42"]:
        p = Plan("return", "held", 2, 1, [], {0: "first", 42: "other"})
        with pytest.raises(ValueError):
            p.feed(json.dumps({"skill": "recall", "seq": wrong}), final=True)


def test_wrong_dual_plan():
    p = Plan("dual", "open", 3, 1, [])
    p.feed('{"skill":"align"}\n{"skill":"clamp"}\n')
    with pytest.raises(ValueError):
        p.feed('{"skill":"raise_high"}', final=True)


def test_late_response_after_stop_is_drained_and_ignored():
    closed = []

    class Fake:
        async def generate(self, *args):
            yield '{"skill":"approach"}\n'
            await asyncio.sleep(0.005)
            yield '{"skill":"grasp"}\n'
            closed.append(True)

    async def run():
        s = Session(parse([]), Fake())
        s.frames.append(camera_frame())
        s.start("stack")
        await asyncio.sleep(0)
        assert s.next_command()["verb"] == "approach"
        s.redirect("stop", "keyboard")
        assert s.next_command() == {"hold": True}
        await asyncio.gather(*s.jobs)
        assert closed and s.plan is None and s.next_command() == {}
        assert any(e["event"] == "discard" for e in s.events)

    asyncio.run(run())


def test_speculation_never_moves_before_final():
    class Fake:
        async def generate(self, *args):
            yield '{"skill":"left"}'

    async def run():
        s = Session(parse([]), Fake())
        s.phase = "held"
        s.frames.append(camera_frame())
        s.speech_start()
        s.partial("A")
        await asyncio.gather(*s.jobs)
        assert s.next_command() == {"hold": True}
        s.quiet = 3
        assert s.next_command() == {}
        s.speech_end("stop")
        assert s.next_command() == {} and s.status == "stopped"

    asyncio.run(run())


@pytest.mark.skipif(
    not Path(".deps/arms/bin/python").exists(), reason="optional Panda dependency"
)
@pytest.mark.parametrize("case", ["clear", "return", "dual"])
def test_real_panda_physics(case, tmp_path):
    out = tmp_path / "trial.json"
    subprocess.run(
        ["./run.sh", "panda", "--fast", "--case", case, "--out", str(out)],
        check=True,
        timeout=90,
    )
    trial = json.loads(out.read_text())
    assert trial["result"]["passed"]
    events = [e["event"] for e in trial["events"]]
    assert "motion" in events
    if case == "clear":
        assert (
            events.index("interrupt") < events.index("removed") < events.index("clear")
        )
    if case == "return":
        assert "recall" in events and trial["result"]["return_mm"] < 20


def test_offline_frames_are_excluded_from_retrieval():
    class Fake:
        async def generate(self, *args):
            yield '{"skill":"ask"}'

    async def run():
        s = Session(parse(["--case", "search"]), Fake())
        s.phase = "held"
        s.frames.extend(camera_frame(i) for i in range(10))
        s.offline.update(range(3))
        proposal = s.propose("return")
        assert min(proposal.index) == 3
        assert not s.offline.intersection(proposal.index)
        await asyncio.gather(*s.jobs)
        assert proposal.done and not proposal.failed

    asyncio.run(run())


def test_conflicting_destination_never_dispatched():
    class Fake:
        async def generate(self, *args):
            yield '{"skill":"left"}'

    async def run():
        s = Session(parse(["--case", "free"]), Fake())
        s.frames.append(camera_frame())
        s.green = -60
        s.green_tick = 0
        s.phase = "held"
        p = Plan("free", "held", 1, 0, [])
        p.feed('{"skill":"left"}', final=True)
        s.plan = p
        assert s.next_command() == {} and s.retried
        await asyncio.gather(*s.jobs)
        assert s.plan.done and not s.plan.failed
        assert s.next_command() == {} and s.status == "conflict"
        assert not any(e["event"] == "act" for e in s.events)

    asyncio.run(run())


def test_published_panda_trace_check():
    result = subprocess.run(
        [sys.executable, "-S", "scripts/panda_report.py"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Primary 59 / 62" in result.stdout
    assert "side-new 12 / 12" in result.stdout
