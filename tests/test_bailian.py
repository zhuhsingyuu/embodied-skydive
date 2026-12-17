"""All requests use a mock transport. All ledgers are temporary."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json

import httpx
import pytest

from embodied.bailian import Bailian, MODEL
from embodied.budget import Budget, HOLD, LIMIT

BASE = "https://example.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"


def test_concurrent_reservations_survive_restart(tmp_path):
    led = tmp_path / "budget.db"

    def charge(_):
        try:
            return Budget(led, HOLD * 2).reserve(MODEL, "act")
        except RuntimeError as error:
            assert "CNY budget" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=5) as pool:
        tickets = list(pool.map(charge, range(5)))
    assert sorted(t for t in tickets if t) == [1, 2]
    b = Budget(led, HOLD * 2)
    assert b.summary()["available_cny"] == 0
    assert b.settle(1, dict(prompt_tokens=100, completion_tokens=12)) == 296
    with pytest.raises(RuntimeError, match="Duplicate"):
        b.settle(1, dict(prompt_tokens=100, completion_tokens=12))
    assert b.summary()["held_cny"] == 6
    assert b.summary()["peak_cny"] == 0.000296
    assert Budget(led, LIMIT + HOLD).summary()["cap_cny"] == 200


@pytest.mark.parametrize(
    "usage",
    [
        {},
        {"prompt_tokens": 1, "completion_tokens": -2},
        {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 5},
    ],
)
def test_bad_usage_retains_full_hold(tmp_path, usage):
    budget = Budget(tmp_path / "budget.db", HOLD)
    key = budget.reserve(MODEL, "check")
    with pytest.raises(RuntimeError, match="retained"):
        budget.settle(key, usage)
    assert budget.summary()["held_cny"] == 6
    with pytest.raises(RuntimeError, match="CNY budget"):
        budget.reserve(MODEL, "act")


@pytest.mark.parametrize(
    "base",
    [
        BASE + "?a=1",
        BASE.replace("https:", "http:"),
        BASE.replace(".com/", ".com.example.org/"),
        BASE.replace("example.", "a@b."),
    ],
)
def test_only_workspace_hosts(base):
    with pytest.raises(ValueError, match="workspace"):
        Bailian(key="dummy", base=base)


def test_stream_and_limits(tmp_path):
    budget = Budget(tmp_path / "budget.db")
    seen = []

    async def handle(req):
        assert str(req.url) == BASE + "/chat/completions"
        data = json.loads(req.content)
        assert data["model"] == MODEL and data["stream_options"]["include_usage"]
        seen.append(data["enable_thinking"])
        frames = [
            {"choices": [{"delta": {"reasoning_content": "discard"}}]},
            {"choices": [{"delta": {"content": "ok"}}]},
            {
                "usage": {
                    "prompt_tokens": 204,
                    "completion_tokens": 22,
                    "total_tokens": 226,
                }
            },
        ]
        return httpx.Response(
            200,
            text="".join("data: " + json.dumps(x) + "\n\n" for x in frames)
            + "data: [DONE]\n\n",
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            model = Bailian(
                key="dummy", base=BASE, budget=budget, max_requests=2, client=client
            )
            assert [x async for x in model.stream_fast_action([])] == ["ok"]
            assert (await model.reflect_low_thinking([])).content == "ok"
            with pytest.raises(RuntimeError, match="request budget"):
                await model.reflect_low_thinking([])
            short = Bailian(
                key="dummy", base=BASE, budget=Budget(budget.path, HOLD), client=client
            )
            with pytest.raises(RuntimeError, match="CNY budget"):
                await short.reflect_low_thinking([])

    asyncio.run(run())
    assert seen == [False, True]
    assert budget.summary()["held_cny"] == 0
    assert budget.summary()["peak_cny"] == 0.001168


def test_failed_http_request_keeps_hold(tmp_path):
    budget = Budget(tmp_path / "budget.db")

    async def handle(req):
        return httpx.Response(503, text="redacted")

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
            model = Bailian(key="dummy", base=BASE, budget=budget, client=client)
            with pytest.raises(RuntimeError, match="HTTP 503") as err:
                await model.reflect_low_thinking([])
            assert "redacted" not in str(err.value)

    asyncio.run(run())
    assert budget.summary()["held_cny"] == 6
