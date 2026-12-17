"""Validate published traces using only offline readers."""

import json
from pathlib import Path

import pytest

from scripts.endurance_report import summarize
from scripts.semantic_depth import TESTS, synthetic_history

DATA = Path("reports/semantic")


def rows(name):
    return list(map(json.loads, (DATA / (name + ".jsonl")).read_text().splitlines()))


def test_retrieval_depth_ground_truth():
    records = synthetic_history()
    assert len(records) == 128 and records[-1]["id"] == 1
    assert "称重" in records[128 - 55]["task"]
    assert "第4组" in records[128 - 28]["task"]
    samples = rows("depth")
    assert len(samples) == len(TESTS)
    for i, (r, (query, key, goal)) in enumerate(zip(samples, TESTS, strict=True), 1):
        assert r["candidate_count"] == 128 and r["case"] == i
        assert (r["text"], r["expected_id"], r["expected_goal"]) == (query, key, goal)
        assert r["pass"] == (r["selected_id"] == key and r["goal"] == goal)
    assert sum(r["pass"] for r in samples) == 13


def test_service_restart_and_preview():
    batch = rows("cloud")
    assert len(batch) == 18
    assert [r["batch"] for r in batch] == [1, 1] + [2] * 16
    previews = [r for r in batch if r["input"].get("preview")]
    assert len(previews) == 10 and sum(r["pass"] for r in previews) == 9
    assert all(not r["result"].get("attempts") for r in previews)
    assert previews[1]["result"]["status"] == "ask"
    assert all(r["result"]["status"] == "ask" for r in previews[6:])
    recall, repair = (r["result"] for r in batch[12:14])
    assert recall["reference"] == 1 and recall["goal"] == "left"
    assert repair["reference"] == 2 and repair["goal"] == "right"
    assert repair["attempts"][0]["review"] == "RETRY_RIGHT"
    assert repair["attempts"][1]["score"]


@pytest.mark.parametrize("backend", ["cloud", "local"])
def test_cascade_in_same_scene(backend):
    cases = {r["case"]: r["result"] for r in rows(backend)}
    a, b, c = cases["cascade"]["attempts"]
    assert a["perception"] == {
        "decision": "RESCAN",
        "issue": "missing",
        "tick": a["end_tick"],
        "result": "recovered",
    }
    assert a["end_tick"] == b["start_tick"] and b["end_tick"] == c["start_tick"]
    assert [t["after"] for t in (a, b, c)] == ["right", "left", "stack"]
    assert [t["review"] for t in (a, b, c)] == ["RETRY_STACK", "RETRY_STACK", "ACCEPT"]
    assert [t["score"] for t in (a, b, c)] == [False, False, True]
    assert cases["cascade"]["status"] == "verified"
    assert cases["blind"]["status"] == "ask" and len(cases["blind"]["attempts"]) == 1
    assert cases["repeat"]["status"] in ("ask", "no_progress")


def test_dont_certify_a_short_run_as_a_full_day(tmp_path):
    short = DATA / "short"
    assert summarize(short)[0] == "passed"
    (tmp_path / "events.jsonl").write_bytes((short / "events.jsonl").read_bytes())
    status = json.loads((short / "status.json").read_text())
    status["duration_s"] = 86400
    (tmp_path / "status.json").write_text(json.dumps(status))
    assert summarize(tmp_path)[0] == "failed"
