"""Paid retrieval-only benchmark over synthetic records. No scene or database writes."""

import argparse
import asyncio
import json
from datetime import UTC, datetime, timedelta

from embodied.resident.review import Planner
from embodied.resident.semantic import describe, select
from scripts.resident_challenges import FIRST, QUERIES, SECOND

AREAS = ("激光刻印", "质量抽检", "清洗", "材料称重", "尺寸测量", "表面抛光", "通电测试")
TESTS = [
    *QUERIES,
    ("放到第八组看零件重不重的地方。", 55, "left"),
    ("Place it where the fourth team checked dimensions.", 28, "right"),
    ("寄给客户以前先把它放回准备包装的暂存处。", 2, "right"),
    ("把它送到某一组做清洁的区域。", None, None),
]


def synthetic_history():
    rows = []
    for i in range(1, 129):
        goal = "left" if i % 2 else "right"
        if i <= 2:
            text = (FIRST, SECOND)[i - 1]
        else:
            group, area = divmod(i - 3, len(AREAS))
            text = f"红块放到{'左' if i % 2 else '右'}侧，供第{group + 1}组进行{AREAS[area]}。"
        rows.append(
            {
                "id": i,
                "goal": goal,
                "source": None,
                "created": (
                    datetime(2026, 1, 1, tzinfo=UTC) + timedelta(hours=i)
                ).isoformat(),
                "details": json.dumps({"text": text}),
            }
        )
    return describe(rows[::-1])


async def run():
    records = synthetic_history()
    planner = Planner("bailian", 2 * len(TESTS), None)
    try:
        for i, (text, key, goal) in enumerate(TESTS, 1):
            n = planner.requests
            choice = await select(planner, text, records, lambda: False)
            actual = choice.source if choice else None
            evidence = next((r for r in records if r["id"] == actual), None)
            resolved = choice.goal(evidence) if choice else None
            result = {
                "case": i,
                "text": text,
                "candidate_count": len(records),
                "expected_id": key,
                "expected_goal": goal,
                "selected_id": actual,
                "goal": resolved,
                "requests": planner.requests - n,
                "pass": key == actual and goal == resolved,
            }
            print(json.dumps(result, ensure_ascii=False), flush=True)
    finally:
        await planner.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", required=True, choices=["bailian"])
    parser.parse_args()
    asyncio.run(run())
