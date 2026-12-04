#!/usr/bin/env python3
"""量链路延迟——`lead` 这个参数只能从实测来。

    python scripts/measure_latency.py --mode bridge --n 15
    python scripts/measure_latency.py --mode adb -n 15

报 p50 不要报均值：长尾才是让你掉 GREAT 的那部分。
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rhythm.device import AdbInjector, AdbSource, Bridge, BridgeSource  # noqa: E402


def stats(samples: list[float]) -> str:
    if not samples:
        return "无数据"
    s = sorted(samples)
    p50 = s[len(s) // 2]
    p95 = s[min(len(s) - 1, int(0.95 * len(s)))]
    return f"p50 {p50:.1f} ms | p95 {p95:.1f} ms | max {s[-1]:.1f} ms | n={len(s)}"


def timeit(fn, n: int, warmup: int = 2) -> list[float]:
    out = []
    for i in range(n + warmup):
        t0 = time.perf_counter()
        fn()
        dt = (time.perf_counter() - t0) * 1000
        if i >= warmup:
            out.append(dt)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["bridge", "adb"], default="bridge")
    ap.add_argument("--n", type=int, default=15)
    ap.add_argument("--base", default="http://127.0.0.1:3091")
    ap.add_argument("--x", type=int, default=540)
    ap.add_argument("--y", type=int, default=1200)
    args = ap.parse_args()

    if args.mode == "bridge":
        bridge = Bridge(base=args.base)

        def shot() -> None:
            bridge.screenshot()

        def see_act() -> None:
            d = bridge.screenshot()
            obs = d.get("observationId")
            if not obs:
                raise RuntimeError("截图未返回 observationId")
            bridge.tap(obs, args.x, args.y)

        try:
            print("抓屏      :", stats(timeit(shot, args.n)))
        except Exception as exc:
            print("抓屏失败：", exc)
            return 1
        try:
            print("看→动     :", stats(timeit(see_act, max(3, args.n // 2))))
        except Exception as exc:
            print("看→动失败：", exc)
    else:
        src, inj = AdbSource(), AdbInjector()
        try:
            print("抓屏      :", stats(timeit(src.read, args.n)))
        except Exception as exc:
            print("抓屏失败：", exc)
            return 1
        try:
            print("注入      :", stats(timeit(lambda: inj.tap(args.x, args.y), args.n)))
        except Exception as exc:
            print("注入失败：", exc)

    print("\n把抓屏的 p50 填进 RealtimeRunner(lead=...)。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
