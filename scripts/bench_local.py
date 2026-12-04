#!/usr/bin/env python3
"""量「一帧要多久」——纯本地、零依赖，可以直接在 Termux 里跑。

    python scripts/bench_local.py
    python scripts/bench_local.py --lanes 7 --seconds 20

它只量计算部分（渲染 / 检测 / 跟踪 / 调度），不碰抓屏与注入。
用处是把延迟预算拆开：如果计算只占 2ms，那 200ms 的端到端延迟就全是通道的锅。
"""

from __future__ import annotations

import argparse
import os
import platform
import subprocess
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rhythm.adaptive import AdaptiveDetector  # noqa: E402
from rhythm.chart import Chart, generate  # noqa: E402
from rhythm.detect import detect_notes  # noqa: E402
from rhythm.render import Field  # noqa: E402
from rhythm.sched import Scheduler  # noqa: E402
from rhythm.track import Tracker  # noqa: E402


def timeit(fn, n: int, warmup: int = 3) -> dict:
    samples = []
    for i in range(n + warmup):
        t0 = time.perf_counter()
        fn()
        dt = (time.perf_counter() - t0) * 1000
        if i >= warmup:
            samples.append(dt)
    s = sorted(samples)
    p50 = s[len(s) // 2]
    p95 = s[min(len(s) - 1, int(0.95 * len(s)))]
    return {"p50": round(p50, 2), "p95": round(p95, 2), "fps": round(1000 / p50, 1) if p50 else 0}


def cpu_hint() -> str:
    """尽量给出「能用」的信息：Android 的 /proc/cpuinfo 没有型号，只有 implementer/part。"""
    vendor = cores = None
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as fh:
            for line in fh:
                key, _, value = line.partition(":")
                if key.strip() == "CPU implementer" and value.strip() == "0x51":
                    vendor = "Qualcomm"
                elif key.strip() == "processor":
                    cores = (cores or 0) + 1
    except OSError:
        pass
    try:
        out = subprocess.run(["lscpu"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if line.startswith("Vendor ID:") and not vendor:
                vendor = line.split(":", 1)[1].strip()
    except Exception:
        pass
    bits = [platform.machine()]
    if vendor:
        bits.insert(0, vendor)
    if cores:
        bits.append(f"{cores} 核")
    return " ".join(bits)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lanes", type=int, default=4)
    ap.add_argument("--bpm", type=float, default=143.0)
    ap.add_argument("--frames", type=int, default=60)
    args = ap.parse_args()

    chart = generate(bpm=args.bpm, bars=8, lanes=args.lanes)
    field = Field(lanes=args.lanes)
    empty = Chart(lanes=args.lanes, notes=[])

    detector = AdaptiveDetector(field)
    for _ in range(3):
        rgb0 = field.render(empty, 0.0)
        detector.observe(rgb0, field.width, field.height)
    detector.freeze()

    tracker = Tracker(field)
    sched = Scheduler()
    state = {"t": 0.0, "rgb": field.render(chart, 0.0)}

    def step_render() -> None:
        state["t"] += 1 / 60
        state["rgb"] = field.render(chart, state["t"])

    def step_detect() -> None:
        detect_notes(state["rgb"], field.width, field.height, field)

    def step_adaptive() -> None:
        detector.detect(state["rgb"], field.width, field.height)

    def step_pipeline_adaptive() -> None:
        state["t"] += 1 / 60
        rgb = field.render(chart, state["t"])
        blobs = detector.detect(rgb, field.width, field.height)
        tracks = tracker.update(state["t"], blobs)
        sched.poll(state["t"], tracks)

    rows = [
        ("渲染一帧", timeit(step_render, args.frames)),
        ("检测（颜色）", timeit(step_detect, args.frames)),
        ("检测（背景差分）", timeit(step_adaptive, args.frames)),
        ("完整一帧（渲染+检测+跟踪+调度）", timeit(step_pipeline_adaptive, args.frames)),
    ]

    print(f"# 本地计算基准")
    print(f"\n- 平台：{platform.system()} {platform.machine()}  Python {platform.python_version()}")
    print(f"- CPU：{cpu_hint()}")
    print(f"- 画布：{field.width}×{field.height}，{args.lanes} 键，谱面 {len(chart.notes)} 音符\n")
    print("| 环节 | p50 | p95 | 折算上限 |")
    print("|---|---|---|---|")
    for name, st in rows:
        print(f"| {name} | {st['p50']} ms | {st['p95']} ms | {st['fps']} fps |")

    budget = rows[-1][1]["p50"]
    print(
        f"\n计算预算 {budget} ms/帧。端到端延迟的大头不在这里——"
        f"adb 抓屏单次 100ms 起步，Termux 里先量通道，再谈优化模型。"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
