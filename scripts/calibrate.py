#!/usr/bin/env python3
"""标定：从一张截图量出 lane 分隔线、判定线，写成 profile。

    python scripts/calibrate.py --image shot.png --lanes 4 --lead 48
    python scripts/calibrate.py --capture bridge --lanes 4      # 直接从设备抓一帧
    python scripts/calibrate.py --image shot.png --show         # 只打印，不存盘

输出 profile.json 给 `RealtimeRunner` 用。自动量出来的值是**候选值**，
截图时最好保证画面是空场（音符还没下来）。
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rhythm.calibrate import Profile, build_profile, describe  # noqa: E402
from rhythm.png import read_png  # noqa: E402


def load_image(path: str):
    with open(path, "rb") as fh:
        return read_png(fh.read())


def capture_frame(mode: str, base: str):
    if mode == "bridge":
        from rhythm.device import Bridge, BridgeSource

        return BridgeSource(Bridge(base=base)).read()
    from rhythm.device import AdbSource

    return AdbSource().read()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", help="截图路径（PNG）")
    ap.add_argument("--capture", choices=["bridge", "adb"], help="直接从设备抓一帧")
    ap.add_argument("--base", default="http://127.0.0.1:3091")
    ap.add_argument("--lanes", type=int, default=4)
    ap.add_argument("--lead", type=float, default=0.0, help="实测延迟 p50，单位 ms")
    ap.add_argument("--delta", type=float, default=32.0, help="背景差分阈值")
    ap.add_argument("--out", default="profile.json")
    ap.add_argument("--show", action="store_true", help="只打印，不写文件")
    args = ap.parse_args()

    if args.image:
        w, h, rgb = load_image(args.image)
    elif args.capture:
        f = capture_frame(args.capture, args.base)
        w, h, rgb = f.width, f.height, f.rgb
    else:
        ap.error("需要 --image 或 --capture")

    profile = build_profile(
        rgb, w, h, lanes=args.lanes, delta=args.delta, lead_ms=args.lead
    )
    print(describe(profile))
    if not profile.lane_edges:
        print("警告：没找到分隔线，画面可能太空或对比度太低，请手工填 lane_edges。", file=sys.stderr)
    if not args.show:
        profile.save(args.out)
        print(f"已写入 {args.out}")
    print(profile.to_json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
