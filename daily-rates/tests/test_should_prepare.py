"""Offline tests for Daily Rates GitHub gate, with no social access."""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from should_prepare import PreparationBlocked, decide_preparation, seconds_until_fresh_window
from posting_slots import slot_for_date, expected_prepare_time

SAST = ZoneInfo("Africa/Johannesburg")
DAY = "2026-11-24"


def moment(hour, minute, sec=0):
    return datetime(2026, 11, 24, hour, minute, sec, tzinfo=SAST)


class PreparationGateTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.TemporaryDirectory()
        self.addCleanup(self.root.cleanup)
        self.path = Path(self.root.name)

    def evaluate(self, hour, minute, *, emergency=False):
        return decide_preparation(
            moment(hour, minute), emergency=emergency, assets_dir=self.path
        )

    def write_pair(self):
        binary = b"TEST_PNG_BYTES_NOT_PUBLICATION_MEDIA"
        (self.path / (DAY + ".png")).write_bytes(binary)
        (self.path / (DAY + ".json")).write_text(json.dumps({
            "status": "VALIDATED", "date_sast": DAY,
            "image": {"filename": DAY + ".png", "sha256": hashlib.sha256(binary).hexdigest()}
        }), encoding="utf-8")

    def test_expected_slot_remains_frozen(self):
        self.assertEqual(slot_for_date(moment(14, 26).date()), (14, 30))
        self.assertEqual(expected_prepare_time(moment(14, 26).date()), (14, 26))

    def test_candidate_26_27_28_minute_windows(self):
        for minute in (26, 27, 28):
            with self.subTest(minute=minute):
                selected, reason = self.evaluate(14, minute)
                self.assertTrue(selected)
                self.assertIn("not yet", reason)

    def test_too_early_and_late_fail_closed(self):
        for hour, minute in ((14, 9), (14, 37), (2, 5), (15, 1)):
            with self.subTest(hour=hour, minute=minute):
                self.assertEqual(self.evaluate(hour, minute)[0], False)

    def test_prewarmer_selects_early_but_fresh_price_window_is_unchanged(self):
        for minute in (10, 15, 16, 21, 25, 26, 27, 28):
            with self.subTest(minute=minute):
                selected, reason = self.evaluate(14, minute)
                self.assertTrue(selected)
                self.assertIn("fresh asset", reason)
        self.assertEqual(seconds_until_fresh_window(moment(14, 15)), 11 * 60)
        self.assertEqual(seconds_until_fresh_window(moment(14, 16)), 10 * 60)
        self.assertEqual(seconds_until_fresh_window(moment(14, 21)), 5 * 60)
        self.assertEqual(seconds_until_fresh_window(moment(14, 26)), 0)
        self.assertEqual(seconds_until_fresh_window(moment(14, 28, 59)), 0)

    def test_prewarmer_never_opens_a_stale_or_cross_day_window(self):
        for hour, minute in ((14, 9), (14, 37), (15, 1)):
            with self.subTest(hour=hour, minute=minute):
                with self.assertRaisesRegex(PreparationBlocked, "prewarm/cutoff"):
                    seconds_until_fresh_window(moment(hour, minute))
        with self.assertRaisesRegex(PreparationBlocked, "clock"):
            seconds_until_fresh_window(datetime(2026, 11, 24, 14, 20))

    def test_late_runner_uses_fresh_generation_window(self):
        for minute in (29,30,35,36):
            self.assertFalse(self.evaluate(14,minute)[0])
            with self.assertRaises(PreparationBlocked):
                seconds_until_fresh_window(moment(14,minute))
        self.assertFalse(self.evaluate(14,37)[0])

    def test_existing_daily_pair_prevents_second_run_while_prewarming(self):
        self.write_pair()
        selected, reason = self.evaluate(14, 16)
        self.assertFalse(selected)
        self.assertIn("no duplicate", reason)

    def test_wait_helper_uses_original_window_and_rechecks_clock(self):
        import wait_until_prepare
        with patch.object(wait_until_prepare, "seconds_until_fresh_window",
                          side_effect=[7, 0]), patch.object(wait_until_prepare.time,
                                                           "sleep") as sleeper:
            self.assertEqual(wait_until_prepare.main(), 0)
            sleeper.assert_called_once_with(7)
        with patch.object(wait_until_prepare, "seconds_until_fresh_window",
                          side_effect=[7, 1]), patch.object(wait_until_prepare.time,
                                                           "sleep"):
            self.assertEqual(wait_until_prepare.main(), 2)

    def test_workflow_preserves_manual_emergency_and_facebook_schedule_gate(self):
        yaml = (Path(__file__).resolve().parents[2] /
                ".github/workflows/daily-rates.yml").read_text()
        self.assertIn('cron: "*/5 9-11 * * *"', yaml)
        self.assertIn('cron: "0,5,10,15,20,25,30,35 12 * * *"', yaml)
        self.assertIn("python daily-rates/wait_until_prepare.py", yaml)
        self.assertIn("github.event_name == 'schedule'", yaml)
        self.assertIn("inputs.backup_trigger == true && inputs.emergency == false", yaml)
        self.assertIn("vars.COINOSWAP_FB_DAILY_PAUSED != 'true'", yaml)
        self.assertIn("backup_trigger:", yaml)
        self.assertIn("default: false", yaml)
        self.assertIn("git rebase origin/main", yaml)
        self.assertIn("fetch-depth: 0", yaml)

    def test_generator_preserves_randomized_target_after_quote_collection(self):
        source = (Path(__file__).resolve().parents[1] / "prepare_rates.py").read_text()
        self.assertLess(source.index("primary, secondary = scheduled_quotes(key, nominal)"), source.index("quote_finished = datetime.now(SAST)"))
        self.assertIn("no shifted slot", source)
        self.assertNotIn("target = max(original_target, safe_target)", source)
        self.assertIn("'eligible':not emergency", source)
        self.assertIn("remaining<=300", source)
        self.assertIn("completed >= target-timedelta(minutes=1)", source)

    def test_emergency_still_requires_today_not_prior_day(self):
        selected, reason = self.evaluate(16, 20, emergency=True)
        self.assertTrue(selected)
        self.assertIn("fresh asset", reason)

    def test_valid_existing_pair_is_noop_even_with_emergency(self):
        self.write_pair()
        for emergency in (False, True):
            result = self.evaluate(14, 26, emergency=emergency)
            self.assertEqual(result[0], False)
            self.assertIn("no duplicate", result[1])

    def test_partial_pair_always_blocks(self):
        (self.path / (DAY + ".png")).write_bytes(b"partial")
        with self.assertRaisesRegex(PreparationBlocked, "incomplete"):
            self.evaluate(14, 26)

    def test_malformed_existing_pair_blocks(self):
        self.write_pair()
        (self.path / (DAY + ".json")).write_text("{", encoding="utf-8")
        with self.assertRaisesRegex(PreparationBlocked, "unreadable"):
            self.evaluate(14, 26)

    def test_mismatched_hash_blocks(self):
        self.write_pair()
        (self.path / (DAY + ".png")).write_bytes(b"changed image")
        with self.assertRaisesRegex(PreparationBlocked, "checksum mismatch"):
            self.evaluate(14, 26)

    def test_wrong_day_and_unvalidated_pair_blocks(self):
        self.write_pair()
        p = self.path / (DAY + ".json")
        for update in ({"date_sast": "2026-11-23"}, {"status": "NOT_VALIDATED"}):
            with self.subTest(update=update):
                obj = json.loads(p.read_text(encoding="utf-8"))
                original = dict(obj)
                obj.update(update)
                p.write_text(json.dumps(obj), encoding="utf-8")
                with self.assertRaisesRegex(PreparationBlocked, "does not match"):
                    self.evaluate(14, 26)
                p.write_text(json.dumps(original), encoding="utf-8")

    def test_naive_timestamp_blocks(self):
        with self.assertRaisesRegex(PreparationBlocked, "clock"):
            decide_preparation(datetime(2026, 11, 24, 14, 26), assets_dir=self.path)


if __name__ == "__main__":
    unittest.main()
