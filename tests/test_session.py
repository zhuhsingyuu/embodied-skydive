import asyncio
import json

import httpx
import pytest

from embodied.__main__ import arguments, episode
from embodied.policy import DeepSeek, parse_robot_action
from embodied.world import Table, PADS


@pytest.mark.parametrize(
    "raw",
    [
        '{"verb":"run_bash","command":"exit"}',
        '{"verb":"pick","extra":3}',
        '{"verb":"place","pad":"Z"}',
        '{"verb":"place","pad":"A"}{"verb":"ask"}',
        "click 128 128",
    ],
)
def test_invalid_command(raw):
    with pytest.raises(ValueError):
        parse_robot_action(raw)


def test_key_does_not_fall_back(monkeypatch):
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "not-a-deepseek-credential")
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        DeepSeek()


@pytest.mark.parametrize(
    "origin,scenario,memory,expected",
    [
        ("A", "return", "real", "A"),
        ("B", "return", "real", "B"),
        ("B", "blocked", "real", None),
        ("A", "return", "off", None),
        ("A", "return", "placebo", None),
        ("A", "sham", "real", "C"),
    ],
)
def test_same_trigger(tmp_path, origin, scenario, memory, expected):
    args = arguments(
        [
            "--start",
            origin,
            "--scenario",
            scenario,
            "--memory",
            memory,
            "--out",
            str(tmp_path),
        ]
    )
    report, path = asyncio.run(episode(args))
    events = [
        json.loads(line) for line in (path / "robot.jsonl").read_text().splitlines()
    ]
    assert report["passed"]
    assert [e["event"] for e in events if e["event"] in {"interrupt", "cancel"}] == [
        "interrupt",
        "cancel",
    ]
    first, second, last = [
        json.loads(e["command"]) for e in events if e["event"] == "action"
    ]
    assert first == {"verb": "pick"} and second == {"verb": "place", "pad": "C"}
    if expected:
        assert last == {"verb": "place", "pad": expected}
        assert (
            report["placed"]
            and report["target"] == expected
            and report["error_mm"] < 38
        )
    else:
        assert last == {"verb": "ask"}
        assert report["holding"] and not report["placed"]
    assert (path / "history.txt").exists()


def test_guard_changes_during_motion():
    async def check():
        t = Table(19, "B")
        task = asyncio.create_task(t.clock(False))
        try:
            await t.pick()
            t.on_travel = lambda: t.insert_book("A")
            with pytest.raises(ValueError, match="became occupied"):
                await t.place(PADS["A"])
            assert t.sense()[1].held()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            t.close()

    asyncio.run(check())


def test_model_transport_offline(tmp_path):
    # Real upstream HTTP serialization and streaming parser, mocked response body.
    calls = []

    async def mock(request):
        assert request.url == httpx.URL("https://api.deepseek.com/chat/completions")
        obj = json.loads(request.content)
        assert obj["model"] == "deepseek-flash" and "chat_template_kwargs" not in obj
        current = obj["messages"][-1]["content"]
        assert current[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        calls.append(obj["stream"])
        if obj["stream"]:
            assert obj["thinking"] == {"type": "disabled"}
            verb = (
                '{"verb":"pick"}' if len(calls) == 1 else '{"verb":"place","pad":"C"}'
            )
            parts = [
                json.dumps({"choices": [{"delta": {"content": chunk}}]})
                for chunk in (verb[:4], verb[4:])
            ]
            return httpx.Response(
                200, text="".join("data: " + x + "\n\n" for x in parts + ["[DONE]"])
            )
        assert (
            obj["thinking"] == {"type": "enabled"} and obj["reasoning_effort"] == "low"
        )
        content = json.dumps(
            {
                "task_completed": len(calls) == 4,
                "should_continue": len(calls) != 4,
                "next_action_plan": "",
            }
        )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    async def check():
        args = arguments(["--scenario", "transfer", "--out", str(tmp_path)])
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            result, _ = await episode(args, DeepSeek(client=client, key="offline-test"))
        assert result["passed"]
        assert calls == [True, False, True, False]

    asyncio.run(check())


def test_cap_blocks_before_outbound_request():
    seen = []

    async def fake(request):
        seen.append(request.url)
        return httpx.Response(200, text="data: [DONE]\n\n")

    async def main():
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake)) as client:
            model = DeepSeek(client=client, key="mock", max_requests=1)

            async def request():
                return [chunk async for chunk in model.stream_fast_action([])]

            await request()
            with pytest.raises(RuntimeError, match="request budget"):
                await request()
            assert len(seen) == 1 and model.requests == 1

    asyncio.run(main())


@pytest.mark.parametrize(
    "scenario,memory,pad",
    [("blocked", "real", "A"), ("return", "off", "B"), ("return", "real", "B")],
)
def test_unsafe_suggestion_is_not_counted_as_asking(tmp_path, scenario, memory, pad):
    from embodied.policy import LocalPolicy

    class ForcePlace(LocalPolicy):
        @staticmethod
        def action(messages):
            packet = json.loads(messages[-1]["content"][0]["text"].split(" ", 1)[1])
            if "原位" in packet["instruction"]:
                return {"verb": "place", "pad": pad}
            return LocalPolicy.action(messages)

    args = arguments(
        [
            "--scenario",
            scenario,
            "--memory",
            memory,
            "--start",
            "A",
            "--out",
            str(tmp_path),
        ]
    )
    result, path = asyncio.run(episode(args, policy=ForcePlace()))
    assert result["status"] == "rejected" and not result["passed"]
    assert result["holding"] and not result["placed"]
    trace = (path / "robot.jsonl").read_text()
    assert (
        "destination occupied"
        if scenario == "blocked"
        else "unknown or conflicting origin"
    ) in trace


@pytest.mark.parametrize("bad_step", ["invalid_check", "invalid_action"])
def test_malformed_response_stops_without_release(tmp_path, bad_step):
    from embodied.policy import LocalPolicy
    from skydive_agent.llm import LLMCallResult

    class BrokenReply(LocalPolicy):
        async def reflect_low_thinking(self, messages):
            if bad_step == "invalid_check":
                return LLMCallResult(content='{"should_continue":true}', usage={})
            return await super().reflect_low_thinking(messages)

        async def stream_fast_action(self, messages):
            if self.action(messages)["verb"] == "place":
                yield '{"verb": "place", "pad": "Z"}'
            else:
                yield json.dumps(self.action(messages))

    args = arguments(["--scenario", "transfer", "--out", str(tmp_path)])
    result, path = asyncio.run(episode(args, policy=BrokenReply()))
    assert result["status"] == bad_step and result["holding"]
    assert not result["passed"] and not result["placed"]
    assert bad_step in (path / "robot.jsonl").read_text()
