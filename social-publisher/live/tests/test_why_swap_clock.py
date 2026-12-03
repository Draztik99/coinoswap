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

    def test_verify_signal_reaches_only_read_only_publisher(self):
        import json
        import tempfile
        from unittest.mock import patch
        import why_swap_clock as clock
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            now = datetime(2026, 12, 3, 21, 0, tzinfo=SAST)
            with patch.object(clock.Path, "read_text", return_value=json.dumps({"date_sast": "2026-12-03", "mode": "verify"})), patch.object(clock, "datetime") as date_clock, patch.object(clock.time, "sleep") as sleep, patch.dict(clock.os.environ, {"GITHUB_OUTPUT": str(output)}):
                date_clock.now.return_value = now
                clock.main()
            self.assertEqual(output.read_text(), "day=2026-12-03\nread_only=true\n")
            sleep.assert_not_called()
