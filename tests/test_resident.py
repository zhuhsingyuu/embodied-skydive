import asyncio
from types import SimpleNamespace

import pytest

from embodied.resident.__main__ import dispatch
from embodied.resident.memory import Memory
from embodied.resident.review import Planner, decision, resolve
from embodied.resident.runtime import Resident


def save(db, tag, goal="left", status="verified"):
    key = db.begin(goal, goal, tag, None)
    db.finish(key, {"status": status}, b"evidence")
    return key


def test_restart_keeps_only_verified_evidence(tmp_path):
    db = Memory(tmp_path)
    key = save(db, "one")
    save(db, "two", "right")
    save(db, "one", "right", "stopped")
    db.begin("left", "left", "unfinished", None)
    db.close()
    db = Memory(tmp_path)
    assert db.history()[0]["status"] == "interrupted"
    assert db.recall("unfinished") is None
    assert db.recall("one") == {"id": key, "goal": "left", "jpeg": b"evidence"}
    assert resolve("repeat", db.recall(None)) == "right"
    assert resolve("opposite", db.recall("one")) == "right"
    assert resolve("opposite", {"goal": "stack"}) is None
    assert db.forget("one") == 2
    assert db.recall("one") is None
    assert db.recall("two") is not None
    db.close()


def test_retention_and_double_finish(tmp_path):
    db = Memory(tmp_path, keep=2)
    save(db, "old")
    save(db, "recent")
    last = save(db, "last")
    assert db.size() == 2 and db.recall("old") is None
    with pytest.raises(RuntimeError):
        db.finish(last, {"status": "ask"})
    db.close()


@pytest.mark.parametrize(
    "word,zone,open_jaw,blocked,score,expected",
    [
        ("ACCEPT", "left", True, False, True, "verified"),
        ("ACCEPT", "left", True, False, False, "ask"),
        ("ACCEPT", "right", True, False, True, "ask"),
        ("RETRY_LEFT", "right", True, False, False, "retry"),
        ("RETRY_RIGHT", "right", True, False, False, "ask"),
        ("RETRY_LEFT", "right", True, True, False, "ask"),
        ("RETRY_LEFT", "right", False, False, False, "ask"),
        ("RETRY_LEFT", "unknown", True, False, False, "ask"),
        ("RETRY_LEFT", "stack", True, False, False, "ask"),
        ("ACCEPT anyway", "left", True, False, True, "ask"),
    ],
)
def test_review_guard(word, zone, open_jaw, blocked, score, expected):
    assert decision(word, "left", zone, open_jaw, blocked, score) == expected


def test_dispatch_rejects_unsafe_requests(tmp_path):
    async def exercise():
        db = Memory(tmp_path)
        agent = Resident(SimpleNamespace(diagnostics=False, backend="local"), db)
        closed = asyncio.Event()
        for request in (
            [],
            {"op": "shutdown", "extra": 1},
            {"op": "run", "action": "left", "seed": True},
            {"op": "run", "action": "repeat", "tag": "../data"},
            {"op": "run", "action": "stack", "tag": "last"},
            {"op": "run", "action": "right", "fault": "yes"},
        ):
            assert (await dispatch(agent, request, closed))["status"] == "invalid"
        assert not closed.is_set()
        assert (await agent.run("repeat"))["status"] == "no_reference"
        assert (await agent.run("left", fault=True))["status"] == "diagnostics_disabled"
        assert not db.size()
        agent.busy = True
        assert (await agent.run("left"))["status"] == "busy"
        assert (await dispatch(agent, {"op": "forget", "tag": "test"}, closed))[
            "status"
        ] == "busy"
        assert (await dispatch(agent, {"op": "stop"}, closed))["status"] == "stopping"
        assert agent.cancel
        db.close()

    asyncio.run(exercise())


def test_review_sends_ordered_frames_without_truth(monkeypatch):
    async def exercise():
        async def mock_review(self, messages):
            text, before, after = messages[0]["content"]
            assert "SECRET" not in text["text"]
            assert before["image_url"]["url"].endswith("YWJj")
            assert after["image_url"]["url"].endswith("ZGVm")
            return SimpleNamespace(content="ACCEPT and retry")

        monkeypatch.setattr(
            "embodied.resident.review.Bailian.__init__", lambda self, **kwargs: None
        )
        monkeypatch.setattr(
            "embodied.resident.review.Bailian.reflect_low_thinking", mock_review
        )
        planner = Planner("bailian", 1, None)
        start = {"jpeg": "YWJj", "tick": 0}
        end = {
            "jpeg": "ZGVm",
            "tick": 10,
            "zone": "left",
            "opened": True,
            "blocked": False,
            "scores": {"SECRET": True},
        }
        try:
            assert await planner.review("left", start, end) == "INVALID"
            with pytest.raises(RuntimeError, match="ceiling"):
                await planner.review("left", start, end)
        finally:
            await planner.close()

    asyncio.run(exercise())


def test_correction_stays_in_scene_and_is_bounded(tmp_path, monkeypatch):
    class WrongPad:
        child = SimpleNamespace(pid=123)

        async def step(self, **msg):
            return {
                "tick": 45,
                "jpeg": "YWJj",
                "zone": "right",
                "scores": {"left": False},
                "opened": True,
                "blocked": False,
            }

        async def close(self):
            pass

    async def exercise():
        db = Memory(tmp_path)
        agent = Resident(
            SimpleNamespace(
                diagnostics=True, backend="local", max_requests=4, fast=True, timeout=2
            ),
            db,
        )
        agent.bridge = WrongPad()
        seen = []

        async def attempt(brain, start, goal, args, record):
            seen.append((brain.correction, goal, agent.bridge))
            return "done"

        monkeypatch.setattr(agent, "attempt", attempt)
        row = await agent.run("left", save="bad")
        assert row["status"] == "retry_limit"
        assert len(seen) == 2 and not seen[0][0] and seen[1][0]
        assert seen[0][1:] == seen[1][1:]
        assert db.recall("bad") is None
        assert (await agent.run("left"))["status"] == "needs_reset"
        db.close()

    asyncio.run(exercise())


def test_historical_photo_does_not_replace_current_observation(monkeypatch):
    from skydive_agent.types import ScreenFrame

    from embodied.stream.brain import Brain

    def capture(self, prompt, frames, offline):
        return prompt, frames

    monkeypatch.setattr(Brain, "generate", capture)
    brain = Planner("local", 2, {"goal": "left", "jpeg": b"previous"})
    now = [ScreenFrame(b"current", 768, 288)]
    prompt, frames = brain.generate("You control a simulated Panda robot.", now, None)
    assert "historical" in prompt and "left" in prompt
    assert [f.jpeg_bytes for f in frames] == [b"previous", b"current"]
    assert len(now) == 1


def test_stop_while_review_pending_vetoes_retry(tmp_path, monkeypatch):
    async def exercise():
        entered = asyncio.Event()
        resume = asyncio.Event()

        class Bridge:
            child = SimpleNamespace(pid=124)

            async def step(self, **msg):
                return {
                    "tick": 45,
                    "jpeg": "YWJj",
                    "zone": "right",
                    "scores": {"left": False},
                    "opened": True,
                    "blocked": False,
                }

            async def close(self):
                pass

        db = Memory(tmp_path)
        agent = Resident(
            SimpleNamespace(
                diagnostics=False, backend="local", max_requests=4, fast=True, timeout=3
            ),
            db,
        )
        agent.bridge = Bridge()

        async def attempt(*args):
            return "done"

        async def review(*args):
            entered.set()
            await resume.wait()
            return "RETRY_LEFT"

        monkeypatch.setattr(Planner, "review", review)
        monkeypatch.setattr(agent, "attempt", attempt)
        job = asyncio.create_task(agent.run("left", save="stop"))
        await asyncio.wait_for(entered.wait(), 1)
        agent.stop()
        resume.set()
        row = await job
        assert len(row["attempts"]) == 1 and row["status"] == "stopped"
        assert db.recall("stop") is None and agent.reset_required
        db.close()

    asyncio.run(exercise())
