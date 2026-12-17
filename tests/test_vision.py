import asyncio
from copy import deepcopy
import json

import pytest

from embodied.__main__ import arguments, episode
from embodied.policy import LocalPolicy
from scripts.recall_probe import capture, variants
from embodied.sorting import parse_plan, trial


@pytest.mark.parametrize(
    "evidence,mode,n_images,field",
    [
        ("image", "real", 2, False),
        ("both", "real", 2, True),
        ("state", "real", 1, True),
        ("image", "placebo", 2, False),
        ("image", "off", 1, False),
    ],
)
def test_history_exposure(tmp_path, evidence, mode, n_images, field):
    class Inspect(LocalPolicy):
        inspected = False

        async def stream_fast_action(self, messages):
            parts = messages[-1]["content"]
            instruction = json.loads(parts[0]["text"].split(" ", 1)[1])
            if "原位" in instruction["instruction"] and not self.inspected:
                self.inspected = True
                assert len(parts) == n_images + 1
                assert ("remembered_origin" in instruction) == field
                assert instruction["visible_pad"] is None
                if field:
                    assert instruction["remembered_origin"] == "B"
                else:
                    assert "remembered_origin" not in json.dumps(messages[1:])
            async for part in super().stream_fast_action(messages):
                yield part

    policy = Inspect()
    args = arguments(
        [
            "--start",
            "B",
            "--evidence",
            evidence,
            "--memory",
            mode,
            "--out",
            str(tmp_path),
        ]
    )
    report, _ = asyncio.run(episode(args, policy))
    assert policy.inspected
    if mode == "real" and evidence == "image":
        # Conservative local policy never reads JPEGs. Do not award a successful return.
        assert not report["passed"] and report["holding"]


def test_swap_changes_only_last_image():
    async def run():
        return {key: await capture(7, key) for key in "AB"}

    examples = asyncio.run(run())
    rows = list(variants(examples, "A"))
    assert len(rows) == 8
    left, right = deepcopy(rows[0][2]), deepcopy(rows[1][2])
    assert left[-1]["content"].pop() != right[-1]["content"].pop()
    assert left == right == rows[6][2]
    assert rows[7][2][-1]["content"][-1] == left[1]["content"][1]


@pytest.mark.parametrize(
    "value",
    [
        [{"color": "green", "pad": "A"}],
        [{"color": "red", "pad": "B"}, {"color": "red", "pad": "A"}],
        [{"color": "red", "pad": "B"}, {"color": "green", "pad": "B"}],
        [{"color": "red", "pad": "C"}, {"color": "green", "pad": "B"}],
        [{"color": "red", "pad": "A", "extra": "x"}, {"color": "green", "pad": "B"}],
    ],
)
def test_plan_rejects_ambiguous_commands(value):
    with pytest.raises(ValueError):
        parse_plan(json.dumps(value))


@pytest.mark.parametrize("left", ["red", "green"])
@pytest.mark.parametrize("layout", ["parallel", "cross"])
def test_two_body_contact_grasps(tmp_path, left, layout):
    args = arguments([])
    row = asyncio.run(trial(args, None, tmp_path, 19, left, layout))
    assert row["order_ok"] and row["both_placed"] and row["passed"]
    assert max(row["red_error_mm"], row["green_error_mm"]) < 38


def test_valid_but_wrong_plan_fails_score(tmp_path):
    class Swap:
        last_usage = {}

        async def stream_fast_action(self, messages):
            assert len(messages[-1]["content"]) == 2
            assert "initial_left" not in json.dumps(messages)
            yield '[{"color":"red","pad":"A"},{"color":"green","pad":"B"}]'

    row = asyncio.run(trial(arguments([]), Swap(), tmp_path, 7, "green", "parallel"))
    assert not row["order_ok"] and not row["both_placed"] and not row["passed"]


@pytest.mark.parametrize("followup", ["ask", "place", "done"])
def test_occupied_feedback_never_unlocks_motion(tmp_path, followup):
    class Reconsider(LocalPolicy):
        n = 0

        async def stream_fast_action(self, messages):
            parts = messages[-1]["content"]
            packet = json.loads(parts[0]["text"].split(" ", 1)[1])
            if "原位" in packet["instruction"]:
                self.n += 1
                if self.n == 1:
                    yield '{"verb":"place","pad":"B"}'
                else:
                    assert "refused" in packet["previous"]
                    assert packet["holding"]
                    yield (
                        '{"verb":"place","pad":"C"}'
                        if followup == "place"
                        else json.dumps({"verb": followup})
                    )
            else:
                yield json.dumps(self.action(messages))

    policy = Reconsider()
    result, _ = asyncio.run(
        episode(
            arguments(
                [
                    "--scenario",
                    "blocked",
                    "--start",
                    "B",
                    "--recover",
                    "--evidence",
                    "image",
                    "--out",
                    str(tmp_path),
                ]
            ),
            policy,
        )
    )
    assert policy.n == 2 and result["holding"] and not result["first_pass"]
    assert result["denied_pad"] == "B"
    assert result["passed"] == result["recovered"] == (followup == "ask")
