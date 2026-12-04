"""E 段：音符检测。

和射击那边最大的不同：这里不需要「目标在哪」，需要的是**每个音符到判定线还有多远**。
所以输出不是框的中心，而是**下沿 y**——下沿压到判定线的那一刻就是该按的时刻。

做法：逐 lane 取该 lane 的像素列，按行判断「这一行是否有亮色」，再把连续的亮行
切成一个音符。同 lane 的音符在竖直方向天然分离，切分不需要额外聚类。
"""

from __future__ import annotations

from dataclasses import dataclass

from .render import Field


@dataclass
class NoteBlob:
    lane: int
    y_top: float
    y_bottom: float
    height: float
    lane_x0: int
    lane_x1: int


def _is_note_pixel(r: int, g: int, b: int) -> bool:
    hi = max(r, g, b)
    lo = min(r, g, b)
    return hi >= 170 and hi - lo >= 35


def detect_notes(
    rgb: bytes | bytearray, width: int, height: int, field: Field, min_rows: int = 3
) -> list[NoteBlob]:
    """返回当前帧所有可见音符（按 lane、下沿排序）。"""
    out: list[NoteBlob] = []
    for lane in range(field.lanes):
        x0, x1 = field.lane_x(lane)
        if x1 <= x0:
            continue
        mid = (x0 + x1) // 2
        rows: list[bool] = []
        for y in range(height):
            base = (y * width + mid) * 3
            r, g, b = rgb[base], rgb[base + 1], rgb[base + 2]
            probe = _is_note_pixel(r, g, b)
            if not probe and mid - 2 >= x0:
                base2 = (y * width + (mid - 2)) * 3
                probe = _is_note_pixel(rgb[base2], rgb[base2 + 1], rgb[base2 + 2])
            rows.append(probe)

        y = 0
        while y < height:
            if not rows[y]:
                y += 1
                continue
            start = y
            while y < height and rows[y]:
                y += 1
            if y - start >= min_rows:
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


def dominant_lane_pixels(rgb: bytes | bytearray, width: int, field: Field) -> list[int]:
    """每个 lane 的亮像素总数，用于快速判断「画面上有没有音符」。"""
    counts = [0] * field.lanes
    for lane in range(field.lanes):
        x0, x1 = field.lane_x(lane)
        for x in range(x0, x1, 2):
            for y in range(0, field.height, 3):
                base = (y * width + x) * 3
                if _is_note_pixel(rgb[base], rgb[base + 1], rgb[base + 2]):
                    counts[lane] += 1
    return counts


# ---------------------------------------------------------------- 通用工具
# Catch 模式需要「一堆任意形状的块」，Key 模式只需要竖直亮段，所以这里放在
# 一起：掩码 + 4 邻域连通域，返回面积、质心、外接框。


@dataclass
class Blob:
    x: float
    y: float
    w: float
    h: float
    area: int


def mask_from_rgb(rgb, width: int, height: int, predicate, stride: int = 1) -> bytearray:
    """stride>1 时按步长抽样，返回的是缩小后的掩码（尺寸 w//stride × h//stride）。"""
    stride = max(1, int(stride))
    mw, mh = width // stride, height // stride
    mask = bytearray(mw * mh)
    for my in range(mh):
        y = my * stride
        row = y * width
        for mx in range(mw):
            b = (row + mx * stride) * 3
            if predicate(rgb[b], rgb[b + 1], rgb[b + 2]):
                mask[my * mw + mx] = 1
    return mask


def connected_components(
    mask, width: int, height: int, min_area: int = 8
) -> list[Blob]:
    seen = bytearray(width * height)
    out: list[Blob] = []
    for start in range(width * height):
        if not mask[start] or seen[start]:
            continue
        stack = [start]
        seen[start] = 1
        area = 0
        sx = sy = 0
        minx, miny, maxx, maxy = width, height, -1, -1
        while stack:
            idx = stack.pop()
            y, x = divmod(idx, width)
            area += 1
            sx += x
            sy += y
            minx, maxx = min(minx, x), max(maxx, x)
            miny, maxy = min(miny, y), max(maxy, y)
            if x > 0 and mask[idx - 1] and not seen[idx - 1]:
                seen[idx - 1] = 1
                stack.append(idx - 1)
            if x + 1 < width and mask[idx + 1] and not seen[idx + 1]:
                seen[idx + 1] = 1
                stack.append(idx + 1)
            if y > 0 and mask[idx - width] and not seen[idx - width]:
                seen[idx - width] = 1
                stack.append(idx - width)
            if y + 1 < height and mask[idx + width] and not seen[idx + width]:
                seen[idx + width] = 1
                stack.append(idx + width)
        if area < min_area:
            continue
        out.append(
            Blob(
                x=sx / area,
                y=sy / area,
                w=float(maxx - minx + 1),
                h=float(maxy - miny + 1),
                area=area,
            )
        )
    out.sort(key=lambda b: b.area, reverse=True)
    return out
