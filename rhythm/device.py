"""真机层：抓屏、注入、实时循环。

和仿真层的关系：仿真用 `render` 产生帧，这里用设备产生帧；后面的
检测 → 跟踪 → 调度 → 判定 完全同一套代码。

两条通道都抽象成同样的两件事：

    source.read() -> Frame(width, height, rgb, observation_id)
    injector.tap(x, y, observation_id)

桥接通道的一次性 `observationId` 决定了「看一帧、动一次」的节奏，
这也正好是音游需要的：每一帧都重新定位，不靠记忆。
"""

from __future__ import annotations

import base64
import json
import logging
import os
import subprocess
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass

from . import png as pnglib
from .adaptive import AdaptiveDetector
from .detect import detect_notes
from .render import Field
from .sched import Scheduler, Windows
from .track import Tracker

log = logging.getLogger(__name__)


@dataclass
class Frame:
    width: int
    height: int
    rgb: bytes
    observation_id: str | None = None


class BridgeError(RuntimeError):
    pass


class Bridge:
    """DSHA 风格本地桥（`/app/ui/*`）。凭据从文件读，不写进 URL。"""

    def __init__(self, base: str = "http://127.0.0.1:3091", headers_path: str | None = None, timeout: float = 12.0):
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.headers_path = headers_path or os.path.expanduser("~/.dsh/.bridge_headers")
        self._headers = self._load_headers()

    def _load_headers(self) -> dict[str, str]:
        if not os.path.exists(self.headers_path):
            return {}
        out: dict[str, str] = {}
        with open(self.headers_path, encoding="utf-8") as fh:
            lines = fh.readlines()
        for line in lines:
            line = line.strip()
            if line and not line.startswith("#") and ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip()
        return out

    def call(self, path: str, params: dict | None = None) -> dict:
        url = f"{self.base}{path}"
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers=self._headers)
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            raise BridgeError(f"{path}: {exc}") from exc
        if isinstance(payload, dict) and isinstance(payload.get("result"), str):
            try:
                return json.loads(payload["result"])
            except json.JSONDecodeError:
                return {"raw": payload["result"]}
        return payload

    def screenshot(self) -> dict:
        data = self.call("/app/ui/screenshot")
        if data.get("ok") is False or data.get("error"):
            raise BridgeError(str(data.get("error") or data.get("code") or data))
        for key in ("image", "png", "imageBase64", "data"):
            if isinstance(data.get(key), str) and len(data[key]) > 64:
                blob = base64.b64decode(data[key])
                if blob.startswith(b"\x89PNG"):
                    _, _, rgb = pnglib.read_png(blob)
                    data["rgb"] = rgb
                break
        return data

    def tap(self, observation_id: str, x: int, y: int) -> dict:
        return self.call(
            "/app/ui/tap",
            {"x": int(x), "y": int(y), "observationId": observation_id, "observe": 0},
        )

    def swipe(
        self,
        observation_id: str,
        dx: int,
        dy: int = 0,
        ms: int = 40,
        anchor: tuple[int, int] = (540, 1200),
    ) -> dict:
        x0, y0 = anchor
        return self.call(
            "/app/ui/swipe",
            {
                "x1": x0,
                "y1": y0,
                "x2": x0 + int(dx),
                "y2": y0 + int(dy),
                "ms": int(ms),
                "observationId": observation_id,
                "observe": 0,
            },
        )


class BridgeSource:
    name = "bridge"

    def __init__(self, bridge: Bridge, stride: int = 1) -> None:
        self.bridge = bridge
        self.stride = stride

    def read(self) -> Frame:
        d = self.bridge.screenshot()
        rgb = d.get("rgb")
        if rgb is None:
            raise BridgeError("截图未返回可解码像素")
        return Frame(int(d.get("width") or 0), int(d.get("height") or 0), rgb, d.get("observationId"))


class BridgeInjector:
    name = "bridge"

    def __init__(self, bridge: Bridge) -> None:
        self.bridge = bridge

    def tap(self, x: int, y: int, observation_id: str | None = None) -> None:
        if observation_id is None:
            raise BridgeError("桥接注入需要同一帧的 observationId")
        self.bridge.tap(observation_id, x, y)

    def swipe(self, dx: int, dy: int, observation_id: str | None = None) -> None:
        if observation_id is None:
            raise BridgeError("桥接注入需要同一帧的 observationId")
        self.bridge.swipe(observation_id, dx, dy)


class AdbSource:
    name = "adb"

    def __init__(self, adb: str = "adb", serial: str | None = None, stride: int = 1) -> None:
        self.adb, self.serial, self.stride = adb, serial, stride

    def _base(self) -> list[str]:
        return [self.adb] + (["-s", self.serial] if self.serial else [])

    def read(self) -> Frame:
        out = subprocess.run(self._base() + ["exec-out", "screencap", "-p"], capture_output=True, timeout=10)
        if out.returncode != 0 or not out.stdout.startswith(b"\x89PNG"):
            raise BridgeError(f"screencap 失败: {out.stderr[:120]!r}")
        w, h, rgb = pnglib.read_png(out.stdout, stride=self.stride)
        return Frame(w, h, rgb)


class AdbInjector:
    name = "adb"

    def __init__(self, adb: str = "adb", serial: str | None = None) -> None:
        self.adb, self.serial = adb, serial
        self.anchor = (540, 1200)

    def tap(self, x: int, y: int, observation_id: str | None = None) -> None:
        base = [self.adb] + (["-s", self.serial] if self.serial else [])
        subprocess.run(base + ["shell", "input", "tap", str(int(x)), str(int(y))], capture_output=True, timeout=10)

    def swipe(self, dx: int, dy: int, observation_id: str | None = None) -> None:
        x0, y0 = self.anchor
        base = [self.adb] + (["-s", self.serial] if self.serial else [])
        subprocess.run(
            base
            + [
                "shell", "input", "swipe",
                str(x0), str(y0), str(x0 + int(dx)), str(y0 + int(dy)), "40",
            ],
            capture_output=True,
            timeout=10,
        )


class NullInjector:
    name = "null"

    def __init__(self) -> None:
        self.taps: list[tuple[int, int]] = []
        self.swipes: list[tuple[int, int]] = []

    def tap(self, x: int, y: int, observation_id: str | None = None) -> None:
        self.taps.append((int(x), int(y)))

    def swipe(self, dx: int, dy: int, observation_id: str | None = None) -> None:
        self.swipes.append((int(dx), int(dy)))


def fit_background(field: Field, source, frames: int = 6) -> AdaptiveDetector:
    """抓几帧空场，学出背景模板。要在音符进入画面前调用（开场那几秒）。"""
    det = AdaptiveDetector(field)
    for _ in range(frames):
        f = source.read()
        det.observe(f.rgb, f.width, f.height)
    det.freeze()
    return det


class RealtimeRunner:
    """真机主循环。

    每一帧：抓屏 → 检测 → 跟踪 → 调度 → 注入。抓屏本身就是节拍器，
    所以这里不 sleep，也不假设固定 fps。
    """

    def __init__(
        self,
        field: Field,
        source,
        injector,
        lead: float = 0.0,
        scroll_init: float = 600.0,
        windows: Windows | None = None,
        warmup_frames: int = 0,
        detector=None,
        clock=None,
    ) -> None:
        self.field = field
        self.source = source
        self.injector = injector
        self.tracker = Tracker(field, scroll_init=scroll_init)
        self.sched = Scheduler(lead=lead, windows=windows or Windows())
        self.warmup_frames = warmup_frames
        self.detector = detector
        self.clock = clock or time.perf_counter
        self.taps: list[dict] = []

    def run(self, max_frames: int = 600, duration: float | None = None) -> dict:
        t0 = self.clock()
        frames = 0
        errors = 0
        while frames < max_frames:
            t = self.clock() - t0
            if duration is not None and t > duration:
                break
            try:
                frame = self.source.read()
            except BridgeError as exc:
                errors += 1
                log.warning("抓屏失败: %s", exc)
                if errors >= 3:
                    break
                continue
            t_read = self.clock() - t0
            if self.detector is not None:
                blobs = self.detector.detect(frame.rgb, frame.width, frame.height)
            else:
                blobs = detect_notes(frame.rgb, frame.width, frame.height, self.field)
            tracks = self.tracker.update(t_read, blobs)
            if frames >= self.warmup_frames:
                for tap in self.sched.poll(t_read, tracks):
                    x0, x1 = self.field.lane_x(tap.lane)
                    self.injector.tap((x0 + x1) // 2, self.field.judge_y, frame.observation_id)
                    self.taps.append(
                        {"lane": tap.lane, "note_t": round(tap.note_t, 4), "issued_at": round(t_read, 4)}
                    )
            frames += 1
        elapsed = self.clock() - t0
        return {
            "frames": frames,
            "fps": round(frames / elapsed, 1) if elapsed else 0,
            "taps": len(self.taps),
            "scroll_est": round(self.tracker.scroll, 1),
            "calibrated": self.tracker.calibrated,
            "errors": errors,
        }
