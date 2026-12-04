"""一次标定，两个游戏。

Malody 和 Malody V 的差别不在算法，在三样静态参数上：

    lane 分隔线的 x   |   判定线 y   |   音符与背景的亮度差

前两个从一张截图里量，第三个由 `AdaptiveDetector` 自己学。所以换游戏 / 换皮肤 /
换皮肤里的「Note Size」之后，跑一遍 `scripts/calibrate.py` 就行，不用改代码。

边界情况说清楚：自动量出来的只是**候选值**，必须人工确认一遍再存盘。
判定线附近有特效、或者截图时正在爆判定光，量出来的 y 会偏。
"""

from __future__ import annotations

import json
import statistics
from dataclasses import asdict, dataclass, field

from .render import Field


@dataclass
class Profile:
    lanes: int = 4
    lane_edges: list[int] = field(default_factory=list)  # 内部分隔线的 x（不含两条外边框）
    judge_y: int = 208
    delta: float = 32.0  # 背景差分阈值
    min_rows: int = 3  # 小于这个高度的亮段当噪声
    lead_ms: float = 0.0  # 实测链路延迟，填 measure_latency 的 p50
    scroll_est: float = 600.0  # 冷启动猜测，运行时会自动收敛
    title: str = "profile"

    def to_field(self) -> Field:
        return Field(lanes=self.lanes, judge_y=self.judge_y, lane_edges=self.lane_edges or None)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, raw: str) -> "Profile":
        return cls(**json.loads(raw))

    @classmethod
    def load(cls, path: str) -> "Profile":
        with open(path, encoding="utf-8") as fh:
            return cls.from_json(fh.read())

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.to_json())


def _col_luminance(rgb, width: int, height: int, step: int = 3) -> list[float]:
    """每列亮度中位数：用中位数而不是均值，画面里有音符时也不会被拉偏。"""
    out = []
    for x in range(width):
        vals = []
        base_x = x * 3
        for y in range(0, int(height * 0.75), step):
            i = (y * width) * 3 + base_x
            vals.append((rgb[i] * 299 + rgb[i + 1] * 587 + rgb[i + 2] * 114) / 1000.0)
        out.append(statistics.median(vals) if vals else 0.0)
    return out


def find_lane_edges(rgb, width: int, height: int, lanes: int = 4) -> list[int]:
    """找 lane 分隔线：比左右两侧都暗的细列。返回内部分隔线的 x。"""
    if lanes < 2:
        return []
    cols = _col_luminance(rgb, width, height)
    scored = []
    for x in range(5, width - 5):
        left = sum(cols[x - 4 : x - 1]) / 3
        right = sum(cols[x + 2 : x + 5]) / 3
        contrast = abs(cols[x] - (left + right) / 2)  # 分隔线可能比底色亮，也可能暗
        if contrast > 3.0:
            scored.append((contrast, x))
    scored.sort(reverse=True)

    chosen: list[int] = []
    min_gap = width / (lanes + 1) * 0.55
    for _, x in scored:
        if all(abs(x - c) > min_gap for c in chosen):
            chosen.append(x)
        if len(chosen) == lanes - 1:
            break
    return sorted(chosen)


def find_judge_y(rgb, width: int, height: int) -> int:
    """判定线：画面下 30% 里最亮的一条水平带（含接收器）。"""
    rows = []
    for y in range(height):
        total = 0
        for x in range(0, width, 3):
            i = (y * width + x) * 3
            total += (rgb[i] * 299 + rgb[i + 1] * 587 + rgb[i + 2] * 114) / 1000.0
        rows.append(total / max(1, len(range(0, width, 3))))

    lo = int(height * 0.7)
    best_y, best_score = lo, -1e9
    for y in range(lo, height - 2):
        around = (rows[max(0, y - 8)] + rows[min(height - 1, y + 8)]) / 2
        score = rows[y] - around
        if score > best_score:
            best_score, best_y = score, y
    return best_y


def build_profile(
    rgb, width: int, height: int, lanes: int = 4, delta: float = 32.0, lead_ms: float = 0.0
) -> Profile:
    edges = find_lane_edges(rgb, width, height, lanes)
    judge_y = find_judge_y(rgb, width, height)
    return Profile(
        lanes=lanes,
        lane_edges=edges,
        judge_y=judge_y,
        delta=delta,
        lead_ms=lead_ms,
    )


def describe(profile: Profile) -> str:
    edges = ", ".join(str(e) for e in profile.lane_edges) or "（未找到，需手工填）"
    return (
        f"lanes={profile.lanes}  分隔线 x=[{edges}]  判定线 y={profile.judge_y}  "
        f"delta={profile.delta}  lead={profile.lead_ms}ms"
    )
