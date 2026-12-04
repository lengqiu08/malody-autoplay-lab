import os
import tempfile
import time
import unittest

from rhythm.chart import Chart, Note
from rhythm.device import Bridge, Frame, NullInjector, RealtimeRunner
from rhythm.render import Field


class FakeSource:
    """用真实渲染器造帧，时间按墙钟推进——和真机的时间语义一致。"""

    def __init__(self, chart, field, scroll=620.0):
        self.chart, self.field, self.scroll = chart, field, scroll
        self.t0 = time.perf_counter()

    def _pace(self) -> None:
        # 真机每帧 30-100ms；这里 6ms 让音符每帧移动 ~3px，检测量化误差才不至于盖过速度
        time.sleep(0.006)

    def read(self) -> Frame:
        self._pace()
        t = time.perf_counter() - self.t0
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
        src = FakeSource(chart, field, scroll=620.0)
        inj = NullInjector()
        runner = RealtimeRunner(field, src, inj, lead=0.0, scroll_init=500.0)
        stats = runner.run(max_frames=160, duration=0.95)
        self.assertGreaterEqual(stats["taps"], 2)
        self.assertEqual(stats["errors"], 0)
        self.assertAlmostEqual(stats["scroll_est"], 620.0, delta=40.0)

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
