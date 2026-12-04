import unittest

from rhythm.catch_mode import CatchChart, CatchField, CatchNote
from rhythm.catch_runner import CatchRunner
from rhythm.device import Frame


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class FakeCatchDevice:
    """把「拖动」接线到画面里：注入的 dx 真的会移动接球手。"""

    def __init__(self, chart, field, clock, fall=300.0, dt=1 / 60):
        self.chart, self.field, self.clock = chart, field, clock
        self.fall, self.dt = fall, dt
        self.pos = field.width / 2

    def read(self) -> Frame:
        self.clock.advance(self.dt)
        t = self.clock()
        rgb = self.field.render(self.chart, t, self.pos, self.fall)
        return Frame(self.field.width, self.field.height, rgb, "fake-obs")


class FakeInjector:
    def __init__(self, device) -> None:
        self.device = device
        self.swipes: list[int] = []

    def swipe(self, dx: int, dy: int, observation_id=None) -> None:
        self.swipes.append(dx)
        self.device.pos = self.device.width_clamp(self.device.pos + dx)


class CatchRunnerTest(unittest.TestCase):
    def _world(self):
        field = CatchField()
        chart = CatchChart(
            notes=[CatchNote(0.8, 60.0), CatchNote(1.4, 250.0)],
            fall_px_s=300.0,
        )
        clock = FakeClock()
        dev = FakeCatchDevice(chart, field, clock)
        dev.width_clamp = lambda x: min(field.width - field.catcher_w / 2, max(field.catcher_w / 2, x))
        inj = FakeInjector(dev)
        runner = CatchRunner(field, dev, inj, clock=clock)
        return dev, inj, runner

    def test_tracks_moving_targets(self):
        dev, inj, runner = self._world()
        stats = runner.run(max_frames=110)
        self.assertGreater(stats["swipes"], 5)
        self.assertEqual(stats["errors"], 0)
        self.assertLess(abs(dev.pos - 250.0), 70.0, f"接球手停在 {dev.pos:.0f}，应接近 250")

    def test_deterministic(self):
        a, _, ra = self._world()
        b, _, rb = self._world()
        sa = ra.run(max_frames=60)
        sb = rb.run(max_frames=60)
        self.assertEqual(sa, sb)
        self.assertAlmostEqual(a.pos, b.pos, places=6)

    def test_survives_source_error(self):
        class BadSource:
            def read(self):
                from rhythm.device import BridgeError

                raise BridgeError("boom")

        field = CatchField()
        from rhythm.device import NullInjector

        runner = CatchRunner(field, BadSource(), NullInjector())
        stats = runner.run(max_frames=5)
        self.assertEqual(stats["frames"], 0)
        self.assertGreaterEqual(stats["errors"], 1)


if __name__ == "__main__":
    unittest.main()
