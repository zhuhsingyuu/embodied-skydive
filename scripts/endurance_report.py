"""Independently check the resident log and update a local Markdown report."""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path


def summarize(folder):
    status = json.loads((folder / "status.json").read_text())
    heart = []
    tasks = []
    with (folder / "events.jsonl").open() as file:
        for line in file:
            if not line.endswith("\n"):
                break
            entry = json.loads(line)
            if entry["kind"] == "health":
                heart.append(entry)
            else:
                tasks.append(entry["episode"])
    label = status["status"]
    age = time.time() - datetime.fromisoformat(status["updated_utc"]).timestamp()
    if label == "running" and age > 180:
        label = "stale"
    if not heart:
        raise ValueError("missing health data")
    last = 0
    corrected = 0
    verified = 0
    for i, row in enumerate(tasks, 1):
        attempts = row.get("attempts", [])
        if (
            row.get("status") != "verified"
            or row.get("id") != i
            or row.get("goal") != ("left" if i % 2 else "right")
            or row.get("reference") != (i - 1 or None)
            or row.get("requests") != 0
            or row.get("backend") != "local"
            or len(attempts) != 1 + (i % 6 == 0)
        ):
            label = "failed"
            break
        for attempt in attempts:
            if attempt["start_tick"] != last or attempt["end_tick"] <= last:
                label = "failed"
            last = attempt["end_tick"]
        if not attempts[-1]["score"] or attempts[-1]["after"] != row["goal"]:
            label = "failed"
        if i % 6 == 0:
            if attempts[0]["decision"] != "retry" or attempts[0]["score"]:
                label = "failed"
            corrected += 1
        verified += 1
    if label == "passed" and not (
        len(heart) == status["checks"]
        and heart[-1]["time"] >= status["duration_s"]
        and status["max_gap_s"] <= 120
        and last == status["last_tick"]
        and verified == status["verified"] == status["expected"] == heart[-1]["tasks"]
        and status["retained"] == min(16, verified)
    ):
        label = "failed"

    def bounds(name):
        v = [r[name] / 1024 for r in heart if r[name]]
        return f"{min(v):.1f}–{max(v):.1f} MiB" if v else "待采样"

    labels = {
        "passed": "通过",
        "running": "运行中",
        "failed": "未通过",
        "stale": "心跳已过期",
    }
    text = f"""# 常驻仿真测试 · {labels[label]}

开始于 {status["started_utc"]}，最近一次采样于 {status["updated_utc"]}。

| 观测 | 结果 |
| --- | --- |
| 服务运行时间 | {heart[-1]["time"]:.2f} / {status["duration_s"]} 秒 |
| 任务间隔 | {status["interval_s"]} 秒 |
| 通过任务 | {verified} / {status["expected"]} |
| 错放后纠正 | {corrected} |
| 连续控制步 | {last} |
| 服务健康检查 | {len(heart)} 次 |
| 最大检查间隔 | {status["max_gap_s"]:.2f} 秒 |
| 服务进程驻留内存 | {bounds("agent_kib")} |
| 仿真进程驻留内存 | {bounds("sim_kib")} |

本地规则间歇负载，未调用模型。内存仅按检查时刻采样，未计 GPU 显存。
"""
    return label, text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Refresh summary.md each minute until a final outcome",
    )
    args = parser.parse_args()
    while True:
        state, report = summarize(args.folder)
        if not args.watch:
            print(report)
        else:
            tmp = args.folder / "summary.tmp"
            tmp.write_text(report)
            tmp.replace(args.folder / "summary.md")
        if state in ("failed", "stale"):
            raise SystemExit(1)
        if state == "passed" or not args.watch:
            break
        time.sleep(60)


if __name__ == "__main__":
    main()
