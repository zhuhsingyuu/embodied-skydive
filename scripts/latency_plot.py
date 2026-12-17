"""Render a compact scatter plot, with one point per matched layout and task."""

from statistics import median

from evidence import CASES, ROOT, SEEDS, read


def chart(rows):
    values = {
        (r["case"], int(r["seed"]), r["serial"]): float(r["first_motion_ms"])
        for r in rows
    }
    gains = {
        case: [values[case, s, "True"] - values[case, s, "False"] for s in SEEDS]
        for case in CASES
    }
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1060 468" width="1060" height="468" role="img" aria-labelledby="title">',
        '<title id="title">First motion in 72 paired runs. Positive values favor streaming.</title>',
        '<rect width="1060" height="468" rx="18" fill="#101f2d"/>',
        '<g font-family="DejaVu Sans,Arial,sans-serif" fill="#e5f0f4">',
    ]

    def text(x, y, s, size=16, anchor="start", color="#e5f0f4"):
        out.append(
            f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}">{s}</text>'
        )

    def x(val):
        return round(605 + 0.56 * val, 1)

    text(30, 42, "Time to first motion", 25)
    text(
        30,
        72,
        "12 layouts per task    /    wait for completion minus stream    /    milliseconds",
        15,
        color="#a8bdc9",
    )
    text(190, 113, "Earlier after full reply", 15, color="#ffb27e")
    text(877, 113, "Earlier with streaming", 15, "end", "#72e1c6")
    text(1026, 113, "Median", 15, "end")
    for tick in (-750, -500, -250, 0, 250, 500):
        pos = x(tick)
        color = "#b1c8d4" if tick == 0 else "#304a5c"
        out.append(f'<path d="M{pos} 126V415" stroke="{color}"/>')
        text(pos, 444, str(tick), 14, "middle", "#a4bbc9")
    for i, (case, label) in enumerate(
        zip(
            CASES,
            ("Transfer", "Retarget", "Stop", "Blocked", "Cleared", "Return"),
            strict=True,
        )
    ):
        y = 151 + 48 * i
        text(30, y + 6, label, 17)
        text(1026, y + 6, f"{median(gains[case]):+.0f} ms", 17, "end")
        out.append(f'<path d="M164 {y}H902" stroke="#2a3d4b"/>')
        for j, diff in enumerate(gains[case]):
            color = "#72e1c6" if diff > 0 else "#ffb27e"
            dy = (-10, 3, 10, -4, 9, -9, -1, 8, -11, 1, -6, 11)[j]
            out.append(
                f'<circle cx="{x(diff)}" cy="{y + dy}" r="5.5" fill="{color}" stroke="#101f2d"><title>{SEEDS[j]} · {diff:+.1f} ms</title></circle>'
            )
    return "\n".join([*out, "</g>", "</svg>", ""])


if __name__ == "__main__":
    (ROOT / "assets/latency.svg").write_text(
        chart(read(ROOT / "reports/replication/stream.csv"))
    )
