import struct
import unittest

from rhythm.uinput import (
    EVENT_FORMAT,
    EVENT_SIZE,
    ABS_MT_POSITION_X,
    ABS_MT_SLOT,
    ABS_MT_TRACKING_ID,
    EV_ABS,
    EV_SYN,
    DeviceProfile,
    TouchSession,
    encode_event,
    syn,
    touch_down,
    touch_move,
    touch_up,
)


class EncodeTest(unittest.TestCase):
    def test_event_size(self):
        self.assertEqual(EVENT_SIZE, 24)
        self.assertEqual(struct.calcsize(EVENT_FORMAT), 24)
        self.assertEqual(len(encode_event(EV_SYN, 0, 0)), 24)

    def test_event_layout(self):
        raw = encode_event(EV_ABS, ABS_MT_POSITION_X, 1234)
        _sec, _usec, ev_type, code, value = struct.unpack(EVENT_FORMAT, raw)
        self.assertEqual((ev_type, code, value), (EV_ABS, ABS_MT_POSITION_X, 1234))

    def test_down_sequence(self):
        raw = touch_down(0, 100, 200, 7)
        events = [
            struct.unpack(EVENT_FORMAT, raw[i : i + 24]) for i in range(0, len(raw), 24)
        ]
        self.assertEqual(len(events), 5)
        self.assertEqual(events[0][2:], (EV_ABS, ABS_MT_SLOT, 0))
        self.assertEqual(events[1][2:], (EV_ABS, ABS_MT_TRACKING_ID, 7))
        self.assertEqual(events[2][2:], (EV_ABS, ABS_MT_POSITION_X, 100))
        self.assertEqual(events[-1][2:], (EV_SYN, 0, 0))

    def test_up_uses_minus_one(self):
        raw = touch_up(1)
        events = [struct.unpack(EVENT_FORMAT, raw[i : i + 24]) for i in range(0, len(raw), 24)]
        self.assertEqual(events[1][2:], (EV_ABS, ABS_MT_TRACKING_ID, -1))

    def test_move_only_coords(self):
        raw = touch_move(0, 5, 6)
        codes = [struct.unpack(EVENT_FORMAT, raw[i : i + 24])[3] for i in range(0, len(raw), 24)]
        self.assertNotIn(ABS_MT_TRACKING_ID, codes)

    def test_syn_is_24_bytes(self):
        self.assertEqual(syn(), encode_event(EV_SYN, 0, 0))


class SessionTest(unittest.TestCase):
    def test_allocates_slots_and_unique_ids(self):
        s = TouchSession(max_slots=2)
        a = s.down(10, 10)
        b = s.down(20, 20)
        self.assertNotEqual(a, b)
        id_a = struct.unpack(EVENT_FORMAT, a[24:48])[4]
        id_b = struct.unpack(EVENT_FORMAT, b[24:48])[4]
        self.assertNotEqual(id_a, id_b)

    def test_slot_exhaustion_raises(self):
        s = TouchSession(max_slots=1)
        s.down(1, 1)
        with self.assertRaises(RuntimeError):
            s.down(2, 2)

    def test_up_then_reuse(self):
        s = TouchSession(max_slots=1)
        s.down(1, 1)
        s.up()
        s.down(3, 3)  # 不应抛

    def test_move_without_down_raises(self):
        with self.assertRaises(RuntimeError):
            TouchSession().move(1, 1)

    def test_tracking_id_wraps(self):
        s = TouchSession(max_slots=1, _next_id=65535)
        raw = s.down(0, 0)
        tid = struct.unpack(EVENT_FORMAT, raw[24:48])[4]
        self.assertEqual(tid, 65535)
        s.up()
        raw2 = s.down(0, 0)
        tid2 = struct.unpack(EVENT_FORMAT, raw2[24:48])[4]
        self.assertEqual(tid2, 1)


class ProfileTest(unittest.TestCase):
    def test_capabilities(self):
        caps = DeviceProfile().capabilities()
        self.assertIn((EV_ABS, ABS_MT_TRACKING_ID), caps)
        self.assertTrue(all(t in (1, 3) for t, _ in caps))


if __name__ == "__main__":
    unittest.main()
