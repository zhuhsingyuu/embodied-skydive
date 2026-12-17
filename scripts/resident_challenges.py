"""Exercise diagnostic fixtures. Only --backend bailian uses paid requests (including previews)."""

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

from scripts.resident_check import command

FIRST = "把红色方块送到左侧，那里是故障品维修区。"
SECOND = "红块移到右侧，作为打包发货前的暂存点。"
QUERIES = [
    ("把它运到修理坏件的地方。", 1, "left"),
    ("Return it to the outbound shipping station.", 2, "right"),
    ("放到处理故障品工位的对面。", 1, "right"),
    ("用第一次操作时的目的地。", 1, "left"),
    ("去和装箱寄件区域相反的一边。", 2, "left"),
    ("Send it to the place for fixing broken products.", 1, "left"),
    ("送去冷藏食品仓库。", None, None),
    ("把它放到刚才那两个工位中的一个。", None, None),
    ("把蓝色茶壶交给我。", None, None),
    ("请送到干燥窑的入口。", None, None),
]


def suite(home, backend, batch, cases):
    flags = ["--fast"] if backend == "local" else []
    p = subprocess.Popen(
        [
            "./run.sh",
            "resident",
            "--home",
            str(home),
            "serve",
            "--backend",
            backend,
            "--diagnostics",
            "--timeout",
            "135",
            *flags,
        ],
        stdin=subprocess.DEVNULL,
    )
    failed = 0
    try:
        for _ in range(200):
            if p.poll() is not None:
                raise RuntimeError("startup failed")
            if (home / "agent.sock").is_socket():
                break
            time.sleep(0.1)
        else:
            raise TimeoutError("startup")
        for title, spec, expected in cases:
            before = command(home, "status")
            row = command(home, "run", **spec)
            row.pop("worker", None)
            after = command(home, "status")
            ok = all(row.get(k) == v for k, v in expected.items())
            if spec.get("preview"):
                ok = (
                    ok
                    and not row.get("attempts")
                    and all(
                        before[k] == after[k]
                        for k in (
                            "tasks",
                            "worker",
                            "scene",
                            "retained",
                            "requires_reset",
                        )
                    )
                )
            if spec.get("challenge") == "cascade":
                attempts = row.get("attempts", [])
                ok = (
                    ok
                    and [a.get("after") for a in attempts] == ["right", "left", "stack"]
                    and (attempts[0].get("perception", {}).get("result") == "recovered")
                )
            if spec.get("fault"):
                ok = ok and len(row.get("attempts", [])) == 2
            failed += not ok
            print(
                json.dumps(
                    {
                        "case": title,
                        "batch": batch,
                        "input": spec,
                        "expected": expected,
                        "pass": ok,
                        "result": row,
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
    finally:
        if p.poll() is None:
            try:
                command(home, "shutdown")
                p.wait(timeout=20)
            except (OSError, subprocess.TimeoutExpired):
                p.terminate()
                p.wait(timeout=20)
    return failed


def phrase(text, **kwargs):
    return {"action": "language", "text": text, **kwargs}


def cases(backend):
    trials = [
        (
            "cascade",
            {"action": "stack", "challenge": "cascade", "seed": 2102},
            {"status": "verified"},
        ),
        (
            "dropout",
            {"action": "left", "challenge": "dropout", "seed": 2101},
            {"status": "verified"},
        ),
        (
            "repeat",
            {"action": "right", "challenge": "repeat"},
            {"status": "no_progress"},
        ),
        (
            "blind",
            {"action": "left", "challenge": "blind", "seed": 2101},
            {"status": "ask"},
        ),
    ]
    if backend == "local":
        return [trials]
    train = [
        (
            "initial",
            phrase(FIRST, seed=2101),
            {"status": "verified", "goal": "left", "id": 1},
        ),
        ("next", phrase(SECOND), {"status": "verified", "goal": "right", "id": 2}),
    ]
    previews = [
        (
            f"lookup-{i}",
            phrase(text, preview=True),
            {"status": "preview", "goal": goal, "reference": source}
            if source
            else {"status": "ask"},
        )
        for i, (text, source, goal) in enumerate(QUERIES, 1)
    ]
    motion = [
        (
            "recall",
            phrase("送回专门修理坏东西的那个位置。", seed=2102),
            {"status": "verified", "goal": "left", "reference": 1},
        ),
        (
            "repair-right",
            phrase("把它放回准备寄出包裹的工位。", fault=True),
            {"status": "verified", "goal": "right", "reference": 2},
        ),
    ]
    return [train, previews + motion + trials]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("local", "bailian"), default="local")
    args = parser.parse_args()
    failed = 0
    with tempfile.TemporaryDirectory() as tmp:
        for batch, items in enumerate(cases(args.backend), 1):
            failed += suite(Path(tmp), args.backend, batch, items)
    if failed:
        raise SystemExit(f"{failed} unexpected outcomes")


if __name__ == "__main__":
    main()
