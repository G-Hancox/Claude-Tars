import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tars_presence as tp  # noqa: E402


class PresenceTests(unittest.TestCase):
    def test_lines(self):
        self.assertIn("at his computer right now", tp.describe(30))
        self.assertIn("probably close by", tp.describe(10 * 60))
        self.assertIn("seems to be away", tp.describe(2 * 3600))
        self.assertIn("just came back", tp.describe(5, away_for_s=3 * 3600))
        self.assertIn("3 hours", tp.describe(5, away_for_s=3 * 3600))
        self.assertEqual(tp.describe(None), "")

    def test_arrival_fires_once_after_being_away(self):
        import tars_idle
        idle = tars_idle.Idle.__new__(tars_idle.Idle)
        seq = iter([45 * 60, 50 * 60, 20, 10, 5])
        with mock.patch.object(tp, "pc_idle_s", lambda: next(seq)):
            got = [idle.noticed_arrival() for _ in range(5)]
        self.assertEqual(got, [False, False, True, False, False])
        self.assertEqual(idle.arrived_after_s, 50 * 60)

    def test_no_arrival_without_being_away(self):
        import tars_idle
        idle = tars_idle.Idle.__new__(tars_idle.Idle)
        seq = iter([10, 600, 20])
        with mock.patch.object(tp, "pc_idle_s", lambda: next(seq)):
            self.assertEqual([idle.noticed_arrival() for _ in range(3)], [False, False, False])


if __name__ == "__main__":
    unittest.main()
