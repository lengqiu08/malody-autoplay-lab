"""自适应检测：用背景差分代替写死的颜色阈值。

为什么需要它：`detect_notes` 的颜色谓词是给自建靶场调的，换成 Malody V（Unity 版）
或任何换了皮肤的界面，主色、描边、背景图全都变，阈值立刻失效。

背景差分的思路很简单，而且与皮肤无关：

1. 校准阶段抓几张**空场帧**（音符还没下来），取每 lane 每行的背景亮度；
2. 运行时的每一帧减掉背景，只有「明显比背景亮」的行才算音符；
3. 静态元素（判定线、接收器、lane 分隔线、HUD、背景图）在差分里自动消失。

代价是它对**动态背景**（会呼吸的谱面背景、粒子特效）会误检——这是已知限制，
解法是把 `delta` 调高，或者避开带强动态背景的皮肤。
"""

from __future__ import annotations

from dataclasses import dataclass

from .detect import NoteBlob, _is_note_pixel
from .render import Field


def _row_luminance(rgb, width: int, x: int, y: int) -> float:
    base = (y * width + x) * 3
    r, g, b = rgb[base], rgb[base + 1], rgb[base + 2]
    return (r * 299 + g * 587 + b * 114) / 1000.0


def _lane_probe_x(field: Field, lane: int) -> list[int]:
    x0, x1 = field.lane_x(lane)
    mid = (x0 + x1) // 2
    return [x for x in (mid, mid - 2, mid + 2) if x0 <= x < x1]


class AdaptiveDetector:
    """背景差分检测器。先 `fit`，再 `detect`。

        det = AdaptiveDetector(field)
        for frame in empty_frames:      # 音符还没进入画面的那几帧
            det.observe(frame.rgb, frame.width, frame.height)
        det.freeze()
        blobs = det.detect(rgb, w, h)
    """

    name = "adaptive"

    def __init__(self, field: Field, delta: float = 32.0, min_rows: int = 3) -> None:
        self.field = field
        self.delta = delta
        self.min_rows = min_rows
        self._bg: list[list[float]] | None = None
        self._samples: list[list[list[float]]] = []

    def observe(self, rgb, width: int, height: int) -> None:
        """喂一张空场帧。可以喂多张，取中位数，抗闪烁。"""
        rows: list[list[float]] = []
        for lane in range(self.field.lanes):
            xs = _lane_probe_x(self.field, lane)
            lane_rows = []
            for y in range(height):
                lum = max(_row_luminance(rgb, width, x, y) for x in xs) if xs else 0.0
                lane_rows.append(lum)
            rows.append(lane_rows)
        self._samples.append(rows)

    def freeze(self) -> None:
        if not self._samples:
            raise RuntimeError("还没有 observe 过任何空场帧")
        n = len(self._samples)
        height = len(self._samples[0][0])
        bg = []
        for lane in range(self.field.lanes):
            lane_rows = []
            for y in range(height):
                vals = sorted(self._samples[k][lane][y] for k in range(n))
                lane_rows.append(vals[n // 2])
            bg.append(lane_rows)
        self._bg = bg
        self._samples = []

    @property
    def ready(self) -> bool:
        return self._bg is not None

    def detect(self, rgb, width: int, height: int) -> list[NoteBlob]:
        if self._bg is None:
            raise RuntimeError("AdaptiveDetector 需要先 fit（observe + freeze）")
        out: list[NoteBlob] = []
        for lane in range(self.field.lanes):
            xs = _lane_probe_x(self.field, lane)
            if not xs:
                continue
            bg = self._bg[lane]
            mask = [False] * height
            for y in range(height):
                lum = max(_row_luminance(rgb, width, x, y) for x in xs)
                mask[y] = lum - bg[y] >= self.delta
            y = 0
            while y < height:
                if not mask[y]:
                    y += 1
                    continue
                start = y
                while y < height and mask[y]:
                    y += 1
                if y - start < self.min_rows:
                    continue
                x0, x1 = self.field.lane_x(lane)
                out.append(
                    NoteBlob(
                        lane=lane,
                        y_top=float(start),
                        y_bottom=float(y - 1),
                        height=float(y - start),
                        lane_x0=x0,
                        lane_x1=x1,
                    )
                )
        return out


class HybridDetector:
    """先试颜色谓词（便宜、准），失败再走背景差分。

    自建靶场里前者就够；接真实游戏时通常只有后者能用。两条路都不通就返回空，
    不要编造音符——空结果会让跟踪器保持预测，比塞假数据安全。
    """

    name = "hybrid"

    def __init__(self, field: Field, adaptive: AdaptiveDetector | None = None) -> None:
        self.field = field
        self.adaptive = adaptive

    def detect(self, rgb, width: int, height: int) -> list[NoteBlob]:
        color = detect_notes_color(rgb, width, height, self.field)
        if color:
            return color
        if self.adaptive is not None and self.adaptive.ready:
            return self.adaptive.detect(rgb, width, height)
        return []


def detect_notes_color(rgb, width: int, height: int, field: Field, min_rows: int = 3) -> list[NoteBlob]:
    """原有的颜色谓词路径（自建靶场用）。保留是为了不改变既有行为。"""
    out: list[NoteBlob] = []
    for lane in range(field.lanes):
        x0, x1 = field.lane_x(lane)
        if x1 <= x0:
            continue
        probe = [x for x in ((x0 + x1) // 2, (x0 + x1) // 2 - 2) if x0 <= x < x1]
        rows = []
        for y in range(height):
            hit = False
            for x in probe:
                base = (y * width + x) * 3
                if _is_note_pixel(rgb[base], rgb[base + 1], rgb[base + 2]):
                    hit = True
                    break
            rows.append(hit)
        y = 0
        while y < height:
            if not rows[y]:
                y += 1
                continue
            start = y
            while y < height and rows[y]:
                y += 1
            if y - start >= min_rows:
                out.append(NoteBlob(lane, float(start), float(y - 1), float(y - start), x0, x1))
    return out
