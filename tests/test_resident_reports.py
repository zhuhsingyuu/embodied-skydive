"""Check the published episode logs without a simulator, network or credentials."""

import json
from pathlib import Path

import pytest


def read(name):
    return [
        json.loads(line)
        for line in (Path("reports/resident") / (name + ".jsonl"))
        .read_text()
        .splitlines()
    ]


@pytest.mark.parametrize("name,count,repairs", [("cloud", 6, 3), ("soak", 64, 10)])
def test_resident_results(name, count, repairs):
    rows = read(name)
    assert len(rows) == count and sum(r["fault"] for r in rows) == repairs
    cloud = name == "cloud"
    if cloud:
        assert [r["batch"] for r in rows] == [1, 1, 1, 2, 2, 2]
        assert [r["reference"] for r in rows] == [None, 1, 1, 2, 2, None]
        assert [r["goal"] for r in rows] == [
            "left",
            "right",
            "left",
            "right",
            "left",
            "stack",
        ]
    last_tick = {}
    for i, row in enumerate(rows, 1):
        assert row["id"] == i and row["retained"] == min(i, 16)
        assert row["status"] == "verified" and row["worker_unchanged"]
        assert row["scene"] == 1 and row["backend"] == ("bailian" if cloud else "local")
        if not cloud:
            assert row["batch"] == 1
            assert row["reference"] == (i - 1 or None)
            assert row["goal"] == ("left" if i % 2 else "right")
        attempts = row["attempts"]
        assert len(attempts) == 1 + row["fault"]
        assert row["requests"] == (len(attempts) * 2 if cloud else 0)
        for j, step in enumerate(attempts):
            assert step["start_tick"] == last_tick.get(row["batch"], 0)
            assert step["end_tick"] > step["start_tick"]
            last_tick[row["batch"]] = step["end_tick"]
            assert step["execution"] == "done"
            assert step["skills"] == ["approach", "grasp", "lift", row["goal"]]
            assert step["completed"][-1] == step["after"]
            if row["fault"] and j == 0:
                assert (
                    step["decision"] == "retry"
                    and step["review"] == "RETRY_" + row["goal"].upper()
                )
                assert not step["score"] and step["after"] != row["goal"]
                assert step["after"] == attempts[1]["before"]
            else:
                assert step["decision"] == "verified" and step["review"] == "ACCEPT"
                assert step["score"] and step["after"] == row["goal"]


def test_failed_pilots_retained():
    for name, total in [("local-pilot", 16), ("cloud-pilot", 6)]:
        rows = read(name)
        assert len(rows) == total
        assert rows[-1]["status"] == "rejected"
        assert all(row["status"] == "verified" for row in rows[:-1])
