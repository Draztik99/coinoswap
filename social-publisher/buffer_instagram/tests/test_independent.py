import unittest
from datetime import datetime
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from independent import due_series
from posting_slots import slot_for_date

class IndependentScheduleTests(unittest.TestCase):
    def test_daily_slot_and_recovery(self):
        now = datetime.fromisoformat('2026-12-07T10:00:00+02:00')
        h,m = slot_for_date(now.date())
        target = now.replace(hour=h,minute=m)
        from datetime import timedelta
        self.assertNotIn('daily-rates', due_series(target-timedelta(seconds=1)))
        self.assertIn('daily-rates', due_series(target))
        self.assertIn('daily-rates', due_series(target+timedelta(hours=2)))
        self.assertIn('daily-rates', due_series(target.replace(hour=19,minute=50)))
        self.assertNotIn('daily-rates', due_series(target.replace(hour=19,minute=51)))
    def test_why_swap_weekdays_only(self):
        self.assertIn('why-swap',due_series(datetime.fromisoformat('2026-12-07T10:30:00+02:00')))
        self.assertNotIn('why-swap',due_series(datetime.fromisoformat('2026-12-06T10:30:00+02:00')))
    def test_weekly_friday_only(self):
        self.assertIn('weekly-gainers',due_series(datetime.fromisoformat('2026-12-11T15:00:00+02:00')))
        self.assertNotIn('weekly-gainers',due_series(datetime.fromisoformat('2026-12-10T15:00:00+02:00')))

if __name__ == '__main__':
    unittest.main()
