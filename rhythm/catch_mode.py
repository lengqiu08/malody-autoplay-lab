"""Catch 模式：一维连续跟踪。

Key 模式是「在正确时刻点一下」，Catch 是「在正确时刻待在正确的 x 上」。
本质是跟踪问题，不是离散调度问题——控制器每一帧都在动，落点要提前算。

三个量：

    x      落点横坐标（水果竖直下落，x 不变）
    T      还有多久到线
    v_max  接球手每秒能横移多少像素

只要 `|x_target - x_now| / T <= v_max`，就一定能接住；来不及，就一定漏。
所以 Catch 的瓶颈是**移动能力**，不是点击精度——和 Key 模式正好相反。
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from .detect import connected_components, mask_from_rgb

BG = (10, 12, 18)
FRUIT = (255, 198, 72)
DROPLET = (255, 120, 160)
CATCHER = (96, 224, 255)
LINE = (60, 66, 84)


@dataclass
class CatchNote:
    t: float  # 到达判定线的时刻
    x: float  # 到达时的横坐标
    kind: str = "fruit"  # fruit | droplet
    vx: float = 0.0  # 横向速度（px/s），0 = 竖直下落；非 0 = 斜线/曲线


@dataclass
class CatchChart:
    notes: list[CatchNote] = field(default_factory=list)
    fall_px_s: float = 260.0

    def __post_init__(self) -> None:
        self.notes.sort(key=lambda n: n.t)

    @property
    def duration(self) -> float:
        return max((n.t for n in self.notes), default=0.0)


def generate(
    bpm: float = 150.0,
    bars: int = 8,
    seed: int = 3,
    width: int = 320,
    curve: float = 0.0,
    curve_vx: float = 55.0,
) -> CatchChart:
    """生成 Catch 谱面：四分音符出水果，中间偶尔撒 dropplet。

    `curve` > 0 时按比例给音符加上横向速度，用来模拟斜线/曲线轨道。
    """
    rng = random.Random(seed)
    beat = 60.0 / bpm
    notes: list[CatchNote] = []
    start = 1.0
    for i in range(bars * 4):
        t = start + i * beat
        x = rng.uniform(40, width - 40)
        vx = rng.uniform(-curve_vx, curve_vx) if rng.random() < curve else 0.0
        notes.append(CatchNote(t=round(t, 4), x=x, vx=round(vx, 2)))
        if rng.random() < 0.35:
            notes.append(CatchNote(t=round(t + beat / 2, 4), x=rng.uniform(30, width - 30), kind="droplet"))
    return CatchChart(notes=notes)


class CatchField:
    def __init__(
        self,
        width: int = 320,
        height: int = 240,
        catch_y: int = 214,
        catcher_w: int = 46,
        note_r: int = 6,
    ) -> None:
        self.width = width
        self.height = height
        self.catch_y = catch_y
        self.catcher_w = catcher_w
        self.note_r = note_r

    def note_y(self, t: float, t_hit: float, fall: float) -> float:
        return self.catch_y - fall * (t_hit - t)

    def render(self, chart: CatchChart, t: float, catcher_x: float, fall: float | None = None) -> bytes:
        fall = fall if fall is not None else chart.fall_px_s
        w, h = self.width, self.height
        buf = bytearray(bytes(BG) * (w * h))

        # 判定线
        for x in range(w):
            i = (self.catch_y * w + x) * 3
            buf[i], buf[i + 1], buf[i + 2] = LINE

        # 水果
        for n in chart.notes:
            y = self.note_y(t, n.t, fall)
            if y < -20 or y > self.catch_y + 10:
                continue
            color = FRUIT if n.kind == "fruit" else DROPLET
            r = self.note_r if n.kind == "fruit" else max(2, self.note_r // 2)
            x = n.x + n.vx * (t - n.t)  # 到达时刻正好在 n.x
            self._disc(buf, x, y, r, color)

        # 接球手：底部的短横条 + 上方一小段弧
        self._rect(buf, catcher_x - self.catcher_w / 2, self.catch_y - 6, self.catcher_w, 8, CATCHER)
        self._disc(buf, catcher_x, self.catch_y - 8, 8, CATCHER)
        return bytes(buf)

    def _rect(self, buf, x0: float, y0: float, w_: float, h_: float, color) -> None:
        for y in range(max(0, int(y0)), min(self.height, int(y0 + h_))):
            base = y * self.width * 3
            for x in range(max(0, int(x0)), min(self.width, int(x0 + w_))):
                i = base + x * 3
                buf[i], buf[i + 1], buf[i + 2] = color

    def _disc(self, buf, cx: float, cy: float, r: float, color) -> None:
        r2 = r * r
        for y in range(max(0, int(cy - r)), min(self.height, int(cy + r) + 1)):
            base = y * self.width * 3
            for x in range(max(0, int(cx - r)), min(self.width, int(cx + r) + 1)):
                if (x - cx) ** 2 + (y - cy) ** 2 <= r2:
                    i = base + x * 3
                    buf[i], buf[i + 1], buf[i + 2] = color


def _is_warm(r: int, g: int, b: int) -> bool:
    """水果与 dropplet 都是暖色（r 高、b 低），dropplet 偏粉但仍在暖色域。"""
    return r > 180 and g > 90 and b < 200 and r - b > 60


def _is_catcher(r: int, g: int, b: int) -> bool:
    return b > 180 and g > 150 and r < 190 and b - r > 80


@dataclass
class CatchFrame:
    catcher_x: float | None
    fruits: list[tuple[float, float]]  # (x, y)


class CatchDetector:
    """对自建靶场的检测：暖色 = 水果，青色 = 接球手。

    接真实游戏时把这两个谓词换成标定值（或者套一层背景差分）即可，
    下游的跟踪与控制完全不用改。
    """

    name = "catch-color"

    def __init__(self, field: CatchField, stride: int = 2) -> None:
        self.field = field
        self.stride = max(1, int(stride))

    def detect(self, rgb, width: int, height: int) -> CatchFrame:
        """stride=2 抽样检测：速度约 4 倍快，代价是 ±2px 的坐标误差。

        Catch 的容差是半个接球手宽（默认 46px），2px 完全可以接受。
        """
        st = self.stride
        mw, mh = width // st, height // st
        warm = mask_from_rgb(rgb, width, height, _is_warm, st)
        catcher_mask = mask_from_rgb(rgb, width, height, _is_catcher, st)
        catcher_blobs = connected_components(catcher_mask, mw, mh, min_area=max(3, 30 // (st * st)))
        catcher_x = catcher_blobs[0].x * st if catcher_blobs else None
        fruits = [(b.x * st, b.y * st) for b in connected_components(warm, mw, mh, min_area=max(2, 8 // st))]
        return CatchFrame(catcher_x=catcher_x, fruits=fruits)


@dataclass
class FruitTrack:
    fid: int
    x: float
    y: float
    t_arrive: float
    last_t: float
    matched: int = 1
    samples: list[tuple[float, float]] = field(default_factory=list)  # (t, x)
    vx: float = 0.0
    x_pred: float = 0.0  # 到达时刻的 x 预测


class CatchTracker:
    """跟踪水果并预测到达时刻；顺带估下落速度。"""

    def __init__(
        self, field: CatchField, fall_init: float = 240.0, tol: float = 22.0, predict_x: bool = True
    ) -> None:
        self.field = field
        self.fall = fall_init
        self.tol = tol
        self.predict_x = predict_x
        self.tracks: list[FruitTrack] = []
        self._next = 1
        self._fall_samples: list[float] = []

    def update(self, t: float, frame: CatchFrame) -> list[FruitTrack]:
        for tr in self.tracks:
            tr.matched = 0
        fresh: list[FruitTrack] = []
        for x, y in frame.fruits:
            best = None
            for tr in self.tracks:
                if tr.matched:
                    continue
                pred = tr.y + self.fall * (t - tr.last_t)
                d = abs(pred - y) + abs(tr.x - x) * 0.5
                if d < self.tol and (best is None or d < best[0]):
                    best = (d, tr)
            if best is None:
                fresh.append(
                    FruitTrack(
                        fid=self._next,
                        x=x,
                        y=y,
                        t_arrive=t + (self.field.catch_y - y) / self.fall,
                        last_t=t,
                        samples=[(t, x)],
                        x_pred=x,
                    )
                )
                self._next += 1
                continue
            tr = best[1]
            dt = t - tr.last_t
            if dt > 1e-6:
                v = (y - tr.y) / dt
                if 30.0 < v < 4000.0:
                    self._fall_samples.append(v)
                    self._fall_samples = self._fall_samples[-30:]
                    self.fall = sorted(self._fall_samples)[len(self._fall_samples) // 2]
            tr.x, tr.y, tr.last_t = x, y, t
            tr.t_arrive = t + (self.field.catch_y - y) / self.fall
            tr.samples.append((t, x))
            if len(tr.samples) > 8:
                tr.samples.pop(0)
            tr.vx = _slope(tr.samples) if self.predict_x else 0.0
            tr.x_pred = x + tr.vx * (tr.t_arrive - t)
            tr.matched = 1

        self.tracks += fresh
        self.tracks = [tr for tr in self.tracks if tr.t_arrive > t - 0.15]
        return self.tracks


class CatchController:
    """一维跟踪：朝「下一颗水果的落点」横移，速度按剩余时间反推。"""

    def __init__(self, max_speed: float = 900.0, deadzone: float = 2.0, lead: float = 0.0) -> None:
        self.max_speed = max_speed
        self.deadzone = deadzone
        self.lead = lead
        self._carry = 0.0

    def target(self, tracks: list[FruitTrack], now: float) -> FruitTrack | None:
        """选最早到的一颗；注意用的是 **到达时刻的 x 预测**，不是当前 x。"""
        live = [tr for tr in tracks if tr.t_arrive > now - 0.02]
        if not live:
            return None
        return min(live, key=lambda tr: tr.t_arrive)

    def update(self, dt: float, pos: float, target: FruitTrack | None, now: float) -> int:
        if target is None:
            return 0
        remaining = max(0.0, target.t_arrive - now - self.lead)
        aim = target.x_pred if getattr(target, "x_pred", 0) else target.x
        diff = aim - pos
        if abs(diff) <= self.deadzone:
            return 0
        if remaining <= 1e-3:
            speed = self.max_speed if diff > 0 else -self.max_speed
        else:
            speed = diff / remaining
            speed = max(-self.max_speed, min(self.max_speed, speed))
        self._carry += speed * dt
        out = int(round(self._carry))
        self._carry -= out
        return out


def _slope(samples: list[tuple[float, float]]) -> float:
    """最小二乘拟合 x(t) 的斜率；样本不足 3 个时认为没有横向运动。"""
    n = len(samples)
    if n < 3:
        return 0.0
    tm = sum(s[0] for s in samples) / n
    xm = sum(s[1] for s in samples) / n
    num = sum((s[0] - tm) * (s[1] - xm) for s in samples)
    den = sum((s[0] - tm) ** 2 for s in samples)
    return num / den if den > 1e-9 else 0.0


@dataclass
class CatchResult:
    caught: int = 0
    missed: int = 0
    droplets_caught: int = 0
    errors: list[float] = field(default_factory=list)
    frames: int = 0

    def metrics(self) -> dict:
        total = self.caught + self.missed
        errs = sorted(self.errors)
        return {
            "notes": total,
            "caught": self.caught,
            "missed": self.missed,
            "catch_rate": round(self.caught / total * 100, 2) if total else 0.0,
            "mean_abs_err_px": round(sum(errs) / len(errs), 2) if errs else None,
            "p95_abs_err_px": round(errs[min(len(errs) - 1, int(0.95 * len(errs)))], 2) if errs else None,
            "frames": self.frames,
        }


def run(
    chart: CatchChart | None = None,
    fps: float = 60.0,
    latency_ms: float = 0.0,
    max_speed: float = 900.0,
    catch_half_width: float = 24.0,
    noisy: float = 0.0,
    seed: int = 5,
    predict_x: bool = True,
) -> CatchResult:
    chart = chart or generate()
    field = CatchField()
    rng = random.Random(seed)
    det = CatchDetector(field)
    tracker = CatchTracker(field, predict_x=predict_x)
    ctrl = CatchController(max_speed=max_speed, lead=latency_ms / 1000.0)

    pos = field.width / 2
    dt = 1.0 / fps
    res = CatchResult()
    judged: set[int] = set()
    t = 0.0
    end = chart.duration + 0.6
    while t <= end:
        rgb = field.render(chart, t, pos)
        frame = det.detect(rgb, field.width, field.height)
        if noisy:
            frame.fruits = [(x + rng.gauss(0, noisy), y) for x, y in frame.fruits]
        tracks = tracker.update(t, frame)
        tgt = ctrl.target(tracks, t)
        cmd = ctrl.update(dt, pos, tgt, t)
        pos = min(field.width - field.catcher_w / 2, max(field.catcher_w / 2, pos + cmd))

        for n in chart.notes:
            if n.t <= t and id(n) not in judged:
                judged.add(id(n))
                err = abs(pos - n.x)
                res.errors.append(err)
                if err <= catch_half_width:
                    res.caught += 1
                    if n.kind == "droplet":
                        res.droplets_caught += 1
                else:
                    res.missed += 1
        res.frames += 1
        t += dt
    return res
