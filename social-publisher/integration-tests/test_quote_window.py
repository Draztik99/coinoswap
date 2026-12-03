import json
import sys
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "daily-rates"))
import prepare_rates as rates


class QuoteWindowTests(unittest.TestCase):
    def test_december_third_quotes_refresh_before_saving(self):
        audit = json.loads((ROOT / "docs/daily-rates/2026-12-03.json").read_text())
        target = datetime.fromisoformat(audit["target_sast"])
        old = {s: a["coinmarketcap"] for s, a in audit["coins"].items()}
        new = {s: dict(q, updated_sast=(target - timedelta(minutes=2)).isoformat()) for s, q in old.items()}
        kraken = {s: dict(a["kraken"], updated_sast=(target - timedelta(minutes=2)).isoformat()) for s, a in audit["coins"].items()}
        with patch.object(rates, "datetime", wraps=datetime) as clock, patch.object(rates, "cmc", side_effect=[old,new]), patch.object(rates, "kraken", return_value=kraken), patch.object(rates.time, "sleep") as sleep:
            clock.now.return_value = target - timedelta(minutes=3)
            self.assertEqual(rates.scheduled_quotes("offline", target), (new, kraken))
            sleep.assert_called_once()
        with patch.object(rates, "datetime", wraps=datetime) as clock, patch.object(rates, "cmc", return_value=old), patch.object(rates, "kraken", return_value=kraken):
            clock.now.return_value = target - timedelta(seconds=62)
            with self.assertRaisesRegex(rates.Block, "expires"):
                rates.scheduled_quotes("offline", target)
