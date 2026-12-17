import json
import subprocess
import sys
from pathlib import Path

import pytest

from embodied.panda.__main__ import parse
from embodied.stream.speech import EnergyGate
from scripts.libero_plans import decode, menu


def test_second_utterance_gate():
    fixed = EnergyGate(450, False)
    adaptive = EnergyGate(450, True)
    for gate in (fixed, adaptive):
        assert gate.observe(1200)
        for _ in range(15):
            gate.observe(520)
        gate.endpoint()
    assert fixed.observe(530)
    assert not adaptive.observe(530)
    assert adaptive.observe(1500)
    for _ in range(15):
        adaptive.observe(15)
    adaptive.endpoint()
    assert adaptive.current == 450


@pytest.mark.parametrize(
    "bad",
    [
        '{"steps":[-1]}',
        '{"steps":[true]}',
        '{"steps":[1]}',
        '{"steps":[0.3]}',
        "[]",
        '{"steps":[0],"extra":2}',
    ],
)
def test_action_id_is_strict(bad):
    with pytest.raises(ValueError):
        decode(bad, [["turn", "stove"]])


def test_menu_has_no_goal_inputs():
    actions = menu({"points": {"bowl_1": [0, 0, 0], "plate_1": [0, 0.1, 0]}})
    assert decode('{"steps":[0]}', actions) == [["place", "bowl_1", "plate_1"]]


def test_visual_handles_require_calibration():
    with pytest.raises(SystemExit):
        parse(["--visual-handles"])
    with pytest.raises(SystemExit):
        parse(["--visual-handles", "--case", "dual", "--front-only"])


@pytest.mark.skipif(
    not Path(".deps/arms/bin/python").exists(), reason="requires the Panda environment"
)
def test_rgbd_handles_integrated(tmp_path):
    dst = tmp_path / "trial.json"
    subprocess.run(
        [
            "./run.sh",
            "panda",
            "--fast",
            "--case",
            "dual",
            "--seed",
            "1701",
            "--visual-handles",
            "--out",
            str(dst),
        ],
        timeout=90,
        check=True,
    )
    data = json.loads(dst.read_text())["result"]
    assert data["visual_handles"] and data["stable"] and data["passed"]


def test_recompute_all_extensions(tmp_path):
    text = subprocess.check_output(
        [
            sys.executable,
            "-S",
            "scripts/extended_report.py",
            "--export-plans",
            str(tmp_path),
        ],
        text=True,
    )
    assert "Earlier pairs 53 of 72" in text
    assert "suites-b success 83 stable 78" in text
    assert len(list(tmp_path.glob("*/*.json"))) == 400
