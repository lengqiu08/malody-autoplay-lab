import os
import tempfile
import time
import unittest

from rhythm.chart import Chart, Note
from rhythm.device import Bridge, Frame, NullInjector, RealtimeRunner
from rhythm.render import Field


class FakeClock:
    """假时钟：让实时循环在测试里完全确定，不受 CI 机器负载影响。"""

    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class FakeSource:
    """用真实渲染器造帧，时间由假时钟推进——语义与真机一致，但可复现。"""

    def __init__(self, chart, field, clock: FakeClock, scroll: float = 620.0, dt: float = 1 / 60):
        self.chart, self.field, self.clock = chart, field, clock
        self.scroll, self.dt = scroll, dt

    def read(self) -> Frame:
        self.clock.advance(self.dt)
        t = self.clock()
        rgb = self.field.render(self.chart, t, self.scroll)
        return Frame(self.field.width, self.field.height, rgb, "fake-obs")


class DeviceTest(unittest.TestCase):
    def test_bridge_headers_parsing(self):
        with tempfile.NamedTemporaryFile("w", suffix=".hdr", delete=False, encoding="utf-8") as fh:
            fh.write("# comment\nX-Token: abc:def\n\nAccept: */*\n")
            path = fh.name
        try:
            b = Bridge(headers_path=path)
            self.assertEqual(b._headers["X-Token"], "abc:def")
            self.assertEqual(b._headers["Accept"], "*/*")
        finally:
            os.unlink(path)

    def test_realtime_runner_taps_and_calibrates(self):
        field = Field(lanes=4)
        chart = Chart(lanes=4, notes=[Note(0, 0.35), Note(1, 0.55), Note(2, 0.75)])
        clock = FakeClock()
        src = FakeSource(chart, field, clock, scroll=620.0)
        inj = NullInjector()
        runner = RealtimeRunner(field, src, inj, lead=0.0, scroll_init=500.0, clock=clock)
        stats = runner.run(max_frames=120, duration=0.95)
        self.assertGreaterEqual(stats["taps"], 2)
        self.assertEqual(stats["errors"], 0)
        self.assertAlmostEqual(stats["scroll_est"], 620.0, delta=20.0)

    def test_null_injector_records(self):
        inj = NullInjector()
        inj.tap(1, 2, None)
        self.assertEqual(inj.taps, [(1, 2)])

    def test_runner_survives_source_error(self):
        class BadSource:
            def read(self):
                from rhythm.device import BridgeError

                raise BridgeError("boom")

        field = Field(lanes=4)
        stats = RealtimeRunner(field, BadSource(), NullInjector()).run(max_frames=10)
        self.assertEqual(stats["frames"], 0)
        self.assertGreaterEqual(stats["errors"], 1)


if __name__ == "__main__":
    unittest.main()
