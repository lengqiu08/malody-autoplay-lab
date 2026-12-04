import unittest

from rhythm.catch_mode import (
    CatchChart,
    CatchDetector,
    CatchField,
    CatchNote,
    CatchTracker,
    generate,
    run,
)


class CatchChartTest(unittest.TestCase):
    def test_deterministic(self):
        a = generate(bars=2, seed=4)
        b = generate(bars=2, seed=4)
        self.assertEqual([(n.t, n.x, n.kind) for n in a.notes], [(n.t, n.x, n.kind) for n in b.notes])

    def test_sorted_and_kinds(self):
        c = generate(bars=3, seed=1)
        self.assertEqual([n.t for n in c.notes], sorted(n.t for n in c.notes))
        self.assertTrue(all(n.kind in ("fruit", "droplet") for n in c.notes))


class CatchRenderDetectTest(unittest.TestCase):
    def test_finds_catcher_and_fruit(self):
        field = CatchField()
        chart = CatchChart(notes=[CatchNote(t=2.0, x=120)])
        rgb = field.render(chart, 1.8, catcher_x=100)
        frame = CatchDetector(field).detect(rgb, field.width, field.height)
        self.assertIsNotNone(frame.catcher_x)
        self.assertAlmostEqual(frame.catcher_x, 100, delta=4)
        self.assertEqual(len(frame.fruits), 1)
        self.assertLess(frame.fruits[0][1], field.catch_y)

    def test_no_fruit_when_far(self):
        field = CatchField()
        chart = CatchChart(notes=[CatchNote(t=9.0, x=120)])
        rgb = field.render(chart, 1.0, catcher_x=100)
        frame = CatchDetector(field).detect(rgb, field.width, field.height)
        self.assertEqual(frame.fruits, [])


class CatchTrackerTest(unittest.TestCase):
    def test_estimates_fall_speed(self):
        field = CatchField()
        chart = CatchChart(notes=[CatchNote(t=2.0, x=150)], fall_px_s=300.0)
        det = CatchDetector(field)
        tr = CatchTracker(field, fall_init=200.0)
        f = 1.35  # 水果在 t=1.29 才进入画面
        for _ in range(20):
            rgb = field.render(chart, f, catcher_x=150, fall=300.0)
            tr.update(f, det.detect(rgb, field.width, field.height))
            f += 1 / 60
        self.assertAlmostEqual(tr.fall, 300.0, delta=40.0)


class CatchSimTest(unittest.TestCase):
    def test_speed_cap_matters(self):
        chart = generate(bpm=150, bars=2, seed=2)
        fast = run(chart, latency_ms=33, max_speed=1500).metrics()
        slow = run(chart, latency_ms=33, max_speed=250).metrics()
        self.assertGreaterEqual(fast["catch_rate"], slow["catch_rate"])

    def test_deterministic(self):
        chart = generate(bpm=150, bars=2, seed=2)
        a = run(chart, latency_ms=33, max_speed=600).metrics()
        b = run(chart, latency_ms=33, max_speed=600).metrics()
        self.assertEqual(a, b)

    def test_curve_prediction_helps_when_speed_limited(self):
        """横向预测只在「移动受限」时才有价值：速度够时两种做法都接得住。"""
        chart = generate(bpm=150, bars=4, curve=1.0, curve_vx=200, seed=3)
        pred = run(chart, latency_ms=33, max_speed=300, predict_x=True).metrics()
        naive = run(chart, latency_ms=33, max_speed=300, predict_x=False).metrics()
        self.assertGreaterEqual(pred["catch_rate"], naive["catch_rate"])

    def test_metrics_shape(self):
        chart = generate(bpm=150, bars=1, seed=2)
        m = run(chart, latency_ms=0, max_speed=900).metrics()
        for key in ("notes", "caught", "missed", "catch_rate", "frames"):
            self.assertIn(key, m)


if __name__ == "__main__":
    unittest.main()
