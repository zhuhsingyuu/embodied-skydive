import asyncio
import json
from types import SimpleNamespace

import pytest

from embodied.resident.__main__ import dispatch
from embodied.resident.memory import Memory
from embodied.resident.review import Planner
from embodied.resident.runtime import Resident
from embodied.resident.semantic import describe, parse_choice, select
from scripts.resident_endurance import check_episode


@pytest.mark.parametrize(
    "raw",
    [
        '{"op":"repeat","id":9}',
        '{"op":"repeat","id":true}',
        '{"op":"repeat","id":1,"id":2}',
        '{"op":"right","id":2}',
        '{"op":"repeat","id":2,"goal":"left"}',
        '{"op":"shell","id":0}',
        '["left",0]',
        "null",
        '{"op":"ask","id":0}',
        'prefix {"op":"left","id":0}',
    ],
)
def test_invalid_reference_never_turns_into_a_command(raw):
    assert parse_choice(raw, {1, 2}) is None


def test_lookup_hides_tags_images_and_failures(tmp_path):
    db = Memory(tmp_path, keep=140)
    for i in range(130):
        key = db.begin("left", "left", "private-label", None)
        db.finish(
            key,
            {
                "status": "verified",
                "text": str(i),
                "attempts": [{"after": "right"}, {"after": "left"}],
            },
            b"photo",
        )
    db.finish(
        db.begin("left", "left", None, None), {"status": "stopped", "text": "failed"}
    )
    db.close()
    db = Memory(tmp_path, keep=140)
    messages = describe(db.candidates())
    assert len(messages) == 128 and messages[-1]["id"] == 3 and messages[0]["id"] == 130
    assert messages[0]["previous_landings"] == ["right"] and messages[0]["repaired"]
    assert all(
        word not in json.dumps(messages)
        for word in ("private-label", "photo", "failed")
    )
    assert db.by_id(131) is None and db.by_id(130)["jpeg"] == b"photo"
    assert db.forget_id(130) == 1 and db.by_id(130) is None
    db.close()


def test_require_model_confirmation_and_honor_cancel():
    async def scenario():
        calls = []

        async def reflect(prompt):
            calls.append(prompt)
            return '{"op":"opposite","id":11}' if len(calls) == 1 else "NO"

        model = SimpleNamespace(remote=True, reflect=reflect)
        records = [{"id": 11, "goal": "right", "task": "ship"}]
        assert (
            await select(model, "other side", records, lambda: False) is None
            and len(calls) == 2
        )
        calls.clear()
        assert (
            await select(model, "other side", records, lambda: True) is None
            and len(calls) == 1
        )

    asyncio.run(scenario())


def test_preview_resolves_after_restart_without_creating_worker(tmp_path, monkeypatch):
    db = Memory(tmp_path)
    key = db.begin("language", "left", None, None)
    db.finish(key, {"status": "verified", "text": "维修区"}, b"proof")
    db.close()
    db = Memory(tmp_path)
    replies = iter(['{"op":"opposite","id":1}', "YES"])

    async def reflect(self, prompt):
        assert "维修区" in prompt
        return next(replies)

    monkeypatch.setattr(Planner, "reflect", reflect)
    agent = Resident(
        SimpleNamespace(
            backend="bailian", max_requests=2, timeout=2, diagnostics=False
        ),
        db,
    )
    result = asyncio.run(agent.run("language", text="修理工位对面", preview=True))
    assert result["goal"] == "right" and result["reference"] == key
    assert agent.bridge is None and db.size() == 1 and not agent.busy
    db.close()


def test_api_guards_and_no_local_model(tmp_path):
    async def exercise():
        db = Memory(tmp_path)
        agent = Resident(SimpleNamespace(backend="local", diagnostics=False), db)

        async def check(**kw):
            return (
                await dispatch(
                    agent, {"op": "run", "action": "language", **kw}, asyncio.Event()
                )
            )["status"]

        assert await check(text="取到打包间") == "model_required"
        assert await check(text="   ") == "invalid"
        assert await check(text="abc\nxy") == "invalid"
        assert await check(text="ab", preview=True, save="any") == "invalid"
        assert await check(text="ab", preview=True, seed=0) == "invalid"
        assert await check(text="ab", challenge="blind") == "diagnostics_disabled"
        assert await check(text="ab", challenge="x") == "invalid"
        assert not db.size()
        db.close()

    asyncio.run(exercise())


def test_endurance_verifier_rejects_stale_ticks_and_worker_replacement():
    task = {
        "status": "verified",
        "requests": 0,
        "goal": "left",
        "worker": 8,
        "reference": None,
        "attempts": [{"start_tick": 0, "end_tick": 7, "score": True, "after": "left"}],
    }
    status = {"tasks": 1, "retained": 1, "worker": 8}
    assert check_episode(task, status, 1, 8, 0) == 7
    with pytest.raises(RuntimeError, match="ticks"):
        check_episode(task, status, 1, 8, 3)
    with pytest.raises(RuntimeError, match="invariant"):
        check_episode(task, status, 1, 9, 0)
