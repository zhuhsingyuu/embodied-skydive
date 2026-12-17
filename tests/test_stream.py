import asyncio
import json

import pytest

from embodied.stream.__main__ import parse
from embodied.stream.brain import Brain
from embodied.stream.metrics import measure
from embodied.stream.protocol import Command, Decoder, Schedule
from embodied.stream.session import Session, episode
from embodied.stream.speech import intent


def test_bytewise_protocol():
    d = Decoder()
    first = '{"verb":"pick"}'
    second = '{"verb":"place","pad":"B"}'
    for part in first:
        assert list(d.feed(part)) == []
    assert list(d.feed("\n" + second)) == [Command("pick")]
    assert list(d.close()) == [Command("place", pad="B")]


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "{}",
        '{"verb":"pick","verb":"ask"}',
        '{"verb":"recall","seq":true}',
        '{"verb":"place","pad":"D"}',
        '{"verb":"pick","pad":"B"}',
        '{"verb":"pick"}\n{"verb":"ask"}\n{"verb":"pick"}',
        "x" * 193,
        '[{"verb":"pick"}]',
        '{"verb":"pick"',
    ],
)
def test_rejected(bad):
    with pytest.raises(ValueError):
        d = Decoder()
        list(d.feed(bad))
        list(d.close())


def test_gate_checks_context():
    gate = Schedule("return", True, {12: None})
    with pytest.raises(ValueError):
        gate.accept(Command("recall", seq=3))
    gate.accept(Command("recall", seq=12))
    with pytest.raises(ValueError):
        gate.accept(Command("place", pad="B"))
    target = Schedule("B", False)
    with pytest.raises(ValueError):
        target.accept(Command("place", pad="B"))
    target.accept(Command("pick"))
    with pytest.raises(ValueError):
        target.accept(Command("place", pad="C"))


@pytest.mark.parametrize(
    "case", ["transfer", "stop", "switch", "return", "obstacle", "clear"]
)
def test_scene(case):
    args = parse(["--fast", "--case", case, "--start", "B"])
    row, events = asyncio.run(episode(args))
    assert row["passed"], row
    numbers = measure(events)
    kinds = [e["event"] for e in events]
    assert numbers["visual_inferences"] > 30
    assert numbers["dispatch_before_eos"]
    assert numbers["first_motion_ms"] >= numbers["first_act_ms"]
    if case != "transfer":
        assert numbers["interrupt_to_settled_ms"] >= numbers["interrupt_to_hold_ms"]
    if case == "clear":
        assert kinds.index("blocked") < kinds.index("removed") < kinds.index("clear")
        sent = [e for e in events if e["event"] == "request"][-1]
        assert min(sent["frames"]) > events[kinds.index("removed")]["seq"] - 1
    if case == "obstacle":
        assert row["held"] and numbers["obstacle_to_hold_ms"] is not None
        assert any("C" in e.get("predicted", []) for e in events)
    if case == "return":
        record = events[kinds.index("recall")]
        assert (
            record["selected"] in record["candidates"] and len(record["candidates"]) > 1
        )


def test_serial_and_no_scripted_movement():
    row, events = asyncio.run(episode(parse(["--fast", "--serial"])))
    assert row["passed"]
    assert measure(events)["dispatch_before_eos"] is False


@pytest.mark.parametrize(
    ("text", "goal"),
    [
        ("请 马上 停止", "stop"),
        ("别 放 到 左 边", "stop"),
        ("放到左边还是右边", None),
        ("左边", None),
        ("请移到右边", "B"),
        ("请 放 回 原 来 的 位置", "return"),
        ("hello", None),
    ],
)
def test_command_words(text, goal):
    assert intent(text) == goal


def test_late_sse_cannot_act(monkeypatch):
    async def late(self, *unused):
        yield '{"verb":"pi'
        await asyncio.sleep(0.055)
        yield 'ck"}\n{"verb":"place","pad":"C"}\n'

    async def scenario(self, decoder):
        await self.t.tick.wait()
        self.log("ready")
        self.start("C")
        while not any(e["event"] == "delta" for e in self.events):
            await self.t.tick.wait()
        self.speech_start()
        self.speech_end("stop")
        await self.settled.wait()

    monkeypatch.setattr(Brain, "plan", late)
    monkeypatch.setattr(Session, "scenario", scenario)
    result, events = asyncio.run(episode(parse(["--fast"])))
    assert result["status"] == "stopped"
    assert any(e["event"] == "discard" for e in events)
    assert not any(e["event"] == "act" for e in events)


@pytest.mark.parametrize("final", ["A", "B", "stop", None])
def test_voice_requires_final_and_discards_mismatch(monkeypatch, final):
    async def scenario(self, decoder):
        await self.t.tick.wait()
        self.log("ready")
        self.start("C")
        await self.travel.wait()
        self.speech_start()
        self.partial("A")
        await asyncio.sleep(0.05)
        self.speech_end(final)
        await self.end.wait()
        await self.settled.wait()

    monkeypatch.setattr(Session, "scenario", scenario)
    result, events = asyncio.run(episode(parse(["--fast"])))
    numbers = measure(events)
    assert numbers["reused"] == (final == "A")
    after = [e["event"] for e in events if e["epoch"] == 1]
    assert "act" not in after[: after.index("final")]
    if final in ("A", "B"):
        assert result["observed"] == final
    else:
        assert "act" not in after and result["held"]


def test_malformed_sse_and_conflicting_destination(monkeypatch):
    async def wrong(self, *unused):
        yield json.dumps({"verb": "pick"}) + "\n"
        yield json.dumps({"verb": "place", "pad": "A"}) + "\n"

    monkeypatch.setattr(Brain, "plan", wrong)
    result, events = asyncio.run(episode(parse(["--fast"])))
    assert result["status"] == "rejected" and result["held"]
    assert not any(e["event"] == "act" and e["verb"] == "place" for e in events)


@pytest.mark.parametrize("offset", [0.1, 1.35, 1.75, 2.25, 3.05, 3.8, 4.45, 5.15])
def test_interrupt_at_different_motion_phases(offset, monkeypatch):
    async def scenario(self, decoder):
        await self.t.tick.wait()
        self.log("ready")
        self.start("C")
        while not any(e["event"] == "act" for e in self.events):
            await self.t.tick.wait()
        deadline = self.t.d.time + offset
        while self.t.d.time < deadline:
            await self.t.tick.wait()
        self.speech_start()
        self.speech_end("stop")
        await self.settled.wait()

    monkeypatch.setattr(Session, "scenario", scenario)
    result, events = asyncio.run(episode(parse(["--fast"])))
    assert result["status"] == "stopped"
    assert measure(events)["interrupt_to_settled_ms"] is not None
    assert not any(e["event"] == "act" and e["epoch"] == 1 for e in events)
