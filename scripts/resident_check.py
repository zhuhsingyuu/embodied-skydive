"""Run a private, disposable resident benchmark. Only --backend bailian spends API credit."""

import argparse
import json
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def command(path, op, **args):
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(160)
        sock.connect(str(path / "agent.sock"))
        sock.sendall((json.dumps(dict(op=op, **args)) + "\n").encode())
        with sock.makefile("rb") as stream:
            return json.loads(stream.readline())


def rss(pid):
    if pid:
        file = Path(f"/proc/{pid}/status")
        if file.exists():
            for line in file.read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])


def batch(path, backend, steps, index):
    flags = ["--fast"] if backend == "local" else []
    proc = subprocess.Popen(
        [
            "./run.sh",
            "resident",
            "--home",
            str(path),
            "serve",
            "--diagnostics",
            "--backend",
            backend,
            "--keep",
            "16",
            *flags,
        ],
        stdin=subprocess.DEVNULL,
    )
    try:
        for _ in range(150):
            if proc.poll() is not None:
                raise RuntimeError("startup failed")
            if (path / "agent.sock").is_socket():
                break
            time.sleep(0.1)
        else:
            raise TimeoutError("socket")
        worker = None
        for spec in steps:
            result = command(path, "run", **spec)
            status = command(path, "status")
            current = result.pop("worker", None)
            if not worker:
                worker = current
            consistent = (
                proc.pid == status["pid"]
                and worker == current == status["worker"]
                and current is not None
            )
            result.update(
                batch=index,
                command=spec,
                retained=status["retained"],
                uptime_s=status["uptime_s"],
                worker_unchanged=consistent,
                agent_rss_kib=rss(proc.pid),
                sim_rss_kib=rss(status["worker"]),
            )
            print(json.dumps(result, separators=(",", ":")), flush=True)
            if result["status"] != "verified" or not consistent:
                raise RuntimeError("see episode log")
    finally:
        if proc.poll() is None:
            try:
                command(path, "shutdown")
                proc.wait(timeout=15)
            except (OSError, subprocess.TimeoutExpired):
                proc.terminate()
                proc.wait(timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("local", "bailian"), default="local")
    parser.add_argument(
        "--rounds", type=int, default=64, help="local continuous tasks only"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        if args.backend == "local":
            steps = [{"action": "left", "save": "last", "seed": 2101}]
            steps.extend(
                {
                    "action": "opposite",
                    "tag": "last",
                    "save": "last",
                    "fault": i % 6 == 0,
                }
                for i in range(2, args.rounds + 1)
            )
            batch(home, args.backend, steps, 1)
        else:
            batch(
                home,
                args.backend,
                [
                    {"action": "left", "seed": 2101, "save": "red"},
                    {"action": "opposite", "tag": "red", "save": "blue"},
                    {"action": "repeat", "tag": "red", "fault": True},
                ],
                1,
            )
            batch(
                home,
                args.backend,
                [
                    {"action": "repeat", "tag": "blue", "seed": 2102},
                    {"action": "opposite", "tag": "blue", "fault": True},
                    {"action": "stack", "fault": True},
                ],
                2,
            )


if __name__ == "__main__":
    main()
