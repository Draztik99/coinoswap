"""Use real registered artwork, while forbidding any external connection."""
import contextlib
import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "social-publisher/live"))
import why_swap_preflight


class ReadOnlyProductionPreflight(unittest.TestCase):
    def test_upcoming_pinned_source_passes_without_network(self):
        stream = io.StringIO()
        with patch("socket.socket.connect", side_effect=AssertionError("Unexpected external request")), contextlib.redirect_stdout(stream):
            why_swap_preflight.main()
        self.assertIn('"status": "PREFLIGHT_READY"', stream.getvalue())
