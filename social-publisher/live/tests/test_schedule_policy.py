import json
import sys
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'daily-rates'))
from schedule_policy import holiday, repeat_allowed
from should_prepare import decide_preparation, resumable, seconds_until_fresh_window, PreparationBlocked
class SchedulePolicyTests(unittest.TestCase):
    def test_recurring_blackout_in_sast(self):
        for day in ('2026-12-25','2027-01-01','2027-12-25','2028-01-01'):
            self.assertTrue(holiday(day))
            now=datetime.fromisoformat(day+'T13:00:00+02:00')
            with tempfile.TemporaryDirectory() as tmp:
                self.assertFalse(decide_preparation(now,emergency=True,assets_dir=Path(tmp))[0])
                self.assertFalse(resumable(now,Path(tmp)))
                with self.assertRaises(PreparationBlocked): seconds_until_fresh_window(now)
        self.assertTrue(holiday(datetime.fromisoformat('2026-12-24T22:05:00+00:00')))
        self.assertFalse(holiday('2026-12-26'))
    def test_holiday_alarm_uses_previous_due_day(self):
        from check_source import latest_due_day
        self.assertEqual(latest_due_day(datetime.fromisoformat('2026-12-25T16:00:00+02:00'),14,55),'2026-12-24')
        self.assertEqual(latest_due_day(datetime.fromisoformat('2027-01-02T08:00:00+02:00'),14,55),'2026-12-31')
    def test_same_campaign_cross_platform_and_repeat_cooldown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            folder=root/'x-publications'; folder.mkdir()
            path=folder/'2026-12-08.json'
            for status in ('PUBLISHED','ACCEPTED','FAILED'):
                path.write_text(json.dumps(dict(coin_key='05-XLM',date_sast='2026-12-08',status=status)))
                self.assertTrue(repeat_allowed(root,'05-XLM','2026-12-08'))
                self.assertFalse(repeat_allowed(root,'20-XLM','2026-12-08'))
                self.assertFalse(repeat_allowed(root,'20-XLM','2026-12-21'))
                self.assertTrue(repeat_allowed(root,'20-XLM','2026-12-22'))
                self.assertTrue(repeat_allowed(root,'20-DOGE','2026-12-21'))
                self.assertFalse(repeat_allowed(root,'20-DOGE','2026-12-25'))
    def test_gram_and_ton_are_same_asset(self):
        from schedule_policy import ticker
        self.assertEqual(ticker('06-TON'),ticker('20-GRAM'))
if __name__=='__main__': unittest.main()
