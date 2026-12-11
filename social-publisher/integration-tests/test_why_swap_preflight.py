"""Use real registered artwork, while forbidding any external connection."""
import contextlib
import io
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "social-publisher/live"))
import why_swap_preflight


class ReadOnlyProductionPreflight(unittest.TestCase):
    def test_upcoming_pinned_source_passes_without_network(self):
        # Test the next eligible date, not merely the next weekday. A missing
        # Facebook receipt can legitimately trigger the cross-channel cooldown.
        why = why_swap_preflight.why
        target = datetime.now(why.SAST).replace(hour=10, minute=30, second=0, microsecond=0)
        if datetime.now(why.SAST) >= target:
            target += timedelta(days=1)
        for _ in range(45):
            if target.weekday() < 5 and not why.holiday(target) and why.next_coin(why.ROOT, target.date().isoformat()) is not None:
                break
            target += timedelta(days=1)
        else:
            self.fail('No eligible source within 45 days; inspect series queue')
        stream = io.StringIO()
        with patch.object(why_swap_preflight, 'datetime', wraps=datetime) as clock, patch("socket.socket.connect", side_effect=AssertionError("Unexpected external request")), contextlib.redirect_stdout(stream):
            clock.now.return_value = target - timedelta(minutes=15)
            why_swap_preflight.main()
        self.assertIn('"status": "PREFLIGHT_READY"', stream.getvalue())

    def test_no_due_publication_does_not_prepare_or_send(self):
        stream = io.StringIO()
        with patch.object(why_swap_preflight.why, 'next_coin', return_value=None), patch.object(why_swap_preflight.why, 'prepare', side_effect=AssertionError('Unexpected preparation')), patch("socket.socket.connect", side_effect=AssertionError("Unexpected external request")), contextlib.redirect_stdout(stream):
            why_swap_preflight.main()
        self.assertIn('No series publication due', stream.getvalue())
