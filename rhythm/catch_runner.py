"""Catch 的真机主循环。

和 Key 的 `RealtimeRunner` 结构一样，差别只有一个：输出不是「点哪里」，
而是「这一帧往哪个方向拖多少像素」。

一个必须正视的约束：桥接通道每次手势都要一个新的 `observationId`，
所以**抓一帧只能动一次**。帧率就等于「抓屏 + 手势」的往返频率，
常见 5-15Hz。这意味着单次拖动的长度必须覆盖一整帧的时间：

    单次拖动 px ≈ 速度需求(px/s) × 帧间隔(s)

10Hz、600px/s 的情况下一次要拖 60px，还在手势能力的范围内；
如果通道只有 3Hz，就需要 200px/帧，手感会明显变顿——这也是真机上要先量延迟的原因。
"""

from __future__ import annotations

import time

from .catch_mode import CatchController, CatchDetector, CatchField, CatchTracker
from .device import BridgeError


class CatchRunner:
    def __init__(
        self,
        field: CatchField,
        source,
        injector,
        controller: CatchController | None = None,
        detector: CatchDetector | None = None,
        fall_init: float = 240.0,
        clock=None,
        max_swipe_px: int = 260,
    ) -> None:
        self.field = field
        self.source = source
        self.injector = injector
        self.detector = detector or CatchDetector(field)
        self.tracker = CatchTracker(field, fall_init=fall_init)
        self.controller = controller or CatchController()
        self.clock = clock or time.perf_counter
        self.max_swipe_px = max_swipe_px
        self.swipes: list[dict] = []

    def run(self, max_frames: int = 300, duration: float | None = None) -> dict:
        t0 = self.clock()
        frames = 0
        errors = 0
        pos = self.field.width / 2
        last_t = 0.0
        while frames < max_frames:
            t = self.clock() - t0
            if duration is not None and t > duration:
                break
            try:
                frame = self.source.read()
            except BridgeError as exc:
                errors += 1
                if errors >= 3:
                    break
                continue
            t_read = self.clock() - t0
            cf = self.detector.detect(frame.rgb, frame.width, frame.height)
            if cf.catcher_x is not None:
                pos = cf.catcher_x
            tracks = self.tracker.update(t_read, cf)
            target = self.controller.target(tracks, t_read)
            dt = t_read - last_t if last_t else 1.0 / 10
            last_t = t_read
            cmd = self.controller.update(max(dt, 1 / 120), pos, target, t_read)
            cmd = max(-self.max_swipe_px, min(self.max_swipe_px, cmd))
            if cmd:
                self.injector.swipe(cmd, 0, frame.observation_id)
                self.swipes.append(
                    {"dx": cmd, "t": round(t_read, 3), "target_x": None if target is None else round(target.x, 1)}
                )
            frames += 1
        elapsed = self.clock() - t0
        return {
            "frames": frames,
            "fps": round(frames / elapsed, 1) if elapsed else 0,
            "swipes": len(self.swipes),
            "fall_est": round(self.tracker.fall, 1),
            "errors": errors,
        }
