#!/usr/bin/env python3
"""Catch 模式仿真：接球率随「移动能力」和「延迟」怎么变。

    python scripts/demo_catch.py
    python scripts/demo_catch.py --json
    python scripts/demo_catch.py --bpm 170 --bars 8
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rhythm.catch_mode import generate, run  # noqa: E402


def table(rows: list[dict], cols: list[str]) -> str:
    head = "| " + " | ".join(cols) + " |"
    sep = "|" + "|".join(["---"] * len(cols)) + "|"
    body = ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join([head, sep, *body])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bpm", type=float, default=150.0)
    ap.add_argument("--bars", type=int, default=6)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    chart = generate(bpm=args.bpm, bars=args.bars, seed=args.seed)
    speed_rows = []
    for vmax in (300, 450, 600, 900, 1500):
        m = run(chart, latency_ms=33, max_speed=vmax).metrics()
        m["vmax"] = vmax
        speed_rows.append(m)

    latency_rows = []
    for lat in (0, 16, 33, 66, 100):
        m = run(chart, latency_ms=lat, max_speed=600).metrics()
        m["latency_ms"] = lat
        latency_rows.append(m)

    payload = {
        "chart": {"notes": len(chart.notes), "bpm": args.bpm, "bars": args.bars},
        "speed_sweep": speed_rows,
        "latency_sweep": latency_rows,
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"谱面：{len(chart.notes)} 音符（{args.bpm:.0f} BPM × {args.bars} 小节）\n")
    print("## 移动能力 vs 接球率（33ms 延迟）\n")
    print(table(speed_rows, ["vmax", "catch_rate", "caught", "missed", "mean_abs_err_px"]))
    print("\n## 延迟 vs 接球率（vmax=600，移动能力受限）\n")
    print(table(latency_rows, ["latency_ms", "catch_rate", "caught", "missed", "mean_abs_err_px"]))
    print(
        "\n结论：Catch 的瓶颈是**横移速度**，不是点击精度。"
        "\n延迟的影响比 Key 模式小：落点是可预测的，控制器每一帧都在修正。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
