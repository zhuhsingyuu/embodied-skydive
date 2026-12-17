"""Regression checks on the released, anonymized benchmark artifacts."""

import gzip
import json
import subprocess
import sys

import pytest

from scripts import evidence as ev

DATA = ev.ROOT / "reports" / "replication"


def fixtures():
    return (
        ev.read(DATA / "stream.csv"),
        json.loads(gzip.decompress((DATA / "events.json.gz").read_bytes())),
        ev.read(DATA / "arms.csv"),
    )


def test_public_trials_are_matched():
    rows, traces, arms = fixtures()
    ev.validate(rows, traces, arms)
    ev.validate_hold(ev.read(DATA / "hold.csv"))
    assert sum(int(r["requests"]) for r in rows) == 1188
    assert sum(r["passed"] == "True" for r in rows) == 137


@pytest.mark.parametrize("fault", ["duplicate", "wrong-clock", "swapped-layout"])
def test_mismatched_trials_are_rejected(fault):
    rows, traces, arms = fixtures()
    if fault == "duplicate":
        rows[0] = rows[1]
    elif fault == "wrong-clock":
        rows[0]["first_motion_ms"] = "1.0"
    else:
        arms[0]["a_x_mm"] = "999"
    with pytest.raises(ValueError):
        ev.validate(rows, traces, arms)


def test_one_good_sample_does_not_imply_a_stable_hold():
    hold = ev.read(DATA / "hold.csv")
    row = next(r for r in hold if r["last_ten"] == "0011111111")
    assert row["official"] == "True" and row["stable"] == "False"
    row["stable"] = "True"
    with pytest.raises(ValueError, match="unstable lift"):
        ev.validate_hold(hold)


def test_report_check_without_packages():
    p = subprocess.run(
        [sys.executable, "-I", "-S", "scripts/evidence.py"],
        cwd=ev.ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "49 / 72" in p.stdout
