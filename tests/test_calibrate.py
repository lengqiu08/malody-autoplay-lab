import unittest

from rhythm.adaptive import AdaptiveDetector
from rhythm.calibrate import Profile, build_profile, find_judge_y, find_lane_edges
from rhythm.chart import Chart, Note
from rhythm.render import Field


def empty_frame(field: Field) -> bytes:
    return field.render(Chart(lanes=field.lanes, notes=[]), 0.0)


class CalibrateTest(unittest.TestCase):
    def test_four_lanes(self):
        f = Field(lanes=4)
        rgb = empty_frame(f)
        self.assertEqual(find_lane_edges(rgb, f.width, f.height, 4), [80, 160, 240])
        self.assertEqual(find_judge_y(rgb, f.width, f.height), 208)

    def test_seven_lanes(self):
        f = Field(lanes=7)
        rgb = empty_frame(f)
        edges = find_lane_edges(rgb, f.width, f.height, 7)
        self.assertEqual(len(edges), 6)
        for i, edge in enumerate(edges):
            self.assertAlmostEqual(edge, (i + 1) * f.width / 7, delta=3)

    def test_profile_roundtrip(self):
        p = Profile(lanes=4, lane_edges=[80, 160, 240], judge_y=208, lead_ms=48)
        p2 = Profile.from_json(p.to_json())
        self.assertEqual(p2.lane_edges, [80, 160, 240])
        self.assertEqual(p2.lead_ms, 48)

    def test_profile_field_uses_edges(self):
        f = Profile(lanes=4, lane_edges=[80, 160, 240], judge_y=208).to_field()
        self.assertEqual(f.lane_x(1), (82, 158))
        self.assertEqual(f.lane_of(170), 2)

    def test_build_profile_from_frame(self):
        f = Field(lanes=4)
        p = build_profile(empty_frame(f), f.width, f.height, lanes=4, lead_ms=30)
        self.assertEqual(p.lane_edges, [80, 160, 240])
        self.assertEqual(p.judge_y, 208)
        self.assertEqual(p.lead_ms, 30)


class AdaptiveTest(unittest.TestCase):
    def _detector(self, field: Field) -> AdaptiveDetector:
        det = AdaptiveDetector(field)
        det.observe(empty_frame(field), field.width, field.height)
        det.freeze()
        return det

    def test_detects_notes(self):
        f = Field(lanes=4)
        det = self._detector(f)
        chart = Chart(lanes=4, notes=[Note(0, 2.0), Note(2, 1.9)])
        blobs = det.detect(f.render(chart, 1.8), f.width, f.height)
        self.assertEqual(sorted(b.lane for b in blobs), [0, 2])

    def test_ignores_static_judge_line(self):
        f = Field(lanes=4)
        det = self._detector(f)
        blobs = det.detect(empty_frame(f), f.width, f.height)
        self.assertEqual(blobs, [])

    def test_survives_theme_change(self):
        """换皮（Malody V 一类）：只换配色，不重调参数，仍然检得到。"""
        f = Field(
            lanes=4,
            note_colors=[(245, 250, 255)],
            bg_top=(38, 22, 64),
            bg_bottom=(12, 10, 28),
        )
        det = self._detector(f)
        chart = Chart(lanes=4, notes=[Note(1, 2.0)])
        blobs = det.detect(f.render(chart, 1.8), f.width, f.height)
        self.assertEqual([b.lane for b in blobs], [1])

    def test_requires_fit(self):
        with self.assertRaises(RuntimeError):
            AdaptiveDetector(Field(lanes=4)).detect(b"", 320, 240)

    def test_multiple_observations_median(self):
        f = Field(lanes=4)
        det = AdaptiveDetector(f)
        for _ in range(3):
            det.observe(empty_frame(f), f.width, f.height)
        det.freeze()
        self.assertTrue(det.ready)


if __name__ == "__main__":
    unittest.main()
