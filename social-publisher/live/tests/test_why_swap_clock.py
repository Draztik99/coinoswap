import sys
import unittest
from datetime import datetime
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from why_swap_clock import delay_for, SAST


class BackupClockTests(unittest.TestCase):
    def test_release_only_today_with_enough_preparation_time(self):
        request = {"date_sast": "2026-12-04", "mode": "scheduled"}
        now = datetime(2026, 12, 4, 10, 5, tzinfo=SAST)
        self.assertEqual(delay_for(request, now), 300)
        self.assertEqual(delay_for(request, now.replace(hour=9, minute=56)), 840)
        self.assertEqual(delay_for(request, now.replace(minute=18)), 0)
        for outside in (now.replace(minute=28), now.replace(day=5), now.replace(hour=9)):
            with self.assertRaises(ValueError):
                delay_for(request, outside)
        with self.assertRaises(ValueError):
            delay_for(dict(request, date_sast="2026-12-05"), now.replace(day=5))
        self.assertIsNone(delay_for(dict(request, mode="verify"), now.replace(hour=20)))
