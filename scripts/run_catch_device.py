#!/usr/bin/env python3
"""Catch 真机循环。

    python scripts/run_catch_device.py --mode bridge --duration 60
    python scripts/run_catch_device.py --mode adb --max-frames 200

跑之前确认屏幕上是你自己的测试界面（或自建 Catch 靶场），并且已经用
`scripts/measure_latency.py` 量过延迟——帧率就是这个循环的天花板。
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rhythm.catch_mode import CatchController, CatchDetector, CatchField  # noqa: E402
from rhythm.catch_runner import CatchRunner  # noqa: E402


def build(mode: str, base: str):
    if mode == "bridge":
        from rhythm.device import Bridge, BridgeInjector, BridgeSource

        bridge = Bridge(base=base)
        return BridgeSource(bridge), BridgeInjector(bridge)
    from rhythm.device import AdbInjector, AdbSource

    return AdbSource(), AdbInjector()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["bridge", "adb"], default="bridge")
    ap.add_argument("--base", default="http://127.0.0.1:3091")
    ap.add_argument("--duration", type=float, default=30.0)
    ap.add_argument("--max-frames", type=int, default=600)
    ap.add_argument("--width", type=int, default=320)
    ap.add_argument("--height", type=int, default=240)
    ap.add_argument("--catch-y", type=int, default=214)
    ap.add_argument("--vmax", type=float, default=900.0,
                    help="接球手横移上限（px/s），按实测通道帧率调")
    args = ap.parse_args()

    field = CatchField(width=args.width, height=args.height, catch_y=args.catch_y)
    source, injector = build(args.mode, args.base)
    runner = CatchRunner(
        field,
        source,
        injector,
        controller=CatchController(max_speed=args.vmax),
        detector=CatchDetector(field),
    )
    print(json.dumps(runner.run(max_frames=args.max_frames, duration=args.duration), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
