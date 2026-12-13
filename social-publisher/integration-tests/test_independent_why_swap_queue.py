"""Exercise each publisher's source stage with the December Kaspa receipts. NO POST."""
from datetime import datetime
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in (
    "social-publisher", "social-publisher/live", "daily-rates",
    "social-publisher/buffer_instagram", "social-publisher/telegram",
)]
from schedule_policy import SAST
import why_swap
from buffer_x import publisher as x
from buffer_linkedin import publisher as linkedin
from buffer_instagram import publisher as instagram_publisher
with patch.dict(sys.modules, {"publisher": instagram_publisher}):
    from buffer_instagram import independent as instagram
# Telegram's script imports its same-directory publisher as a top-level module.
from telegram import publisher as telegram_publisher
with patch.dict(sys.modules, {"publisher": telegram_publisher}):
    from telegram import campaign_independent as telegram

MONDAY = datetime(2026, 12, 14, 10, 30, tzinfo=SAST)
DAY = MONDAY.date().isoformat()
CHANNELS = ("instagram", "linkedin", "telegram", "x")


class IndependentWhySwapQueue(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.repo = Path(temporary.name)
        self.source = ROOT / "docs/why-swap"
        self.base = self.repo / "docs/why-swap"
        self.base.mkdir(parents=True)
        for channel in (*CHANNELS, "facebook"):
            target = self.base / (channel + "-publications")
            target.mkdir()
            if channel == "facebook":
                paths = sorted((self.source / target.name).glob("0[1-7]-*.json"))
                self.assertEqual(len(paths), 7)
            else:
                paths = [self.source / target.name / "2026-12-11.json"]
                self.assertEqual(json.loads(paths[0].read_text())["coin_key"], "08-KAS")
            for path in paths:
                shutil.copyfile(path, target / path.name)

    def receipt(self, channel, key, day=DAY, status="PUBLISHED"):
        (self.base / f"{channel}-publications" / f"{day}.json").write_text(
            json.dumps(dict(coin_key=key, date_sast=day, status=status)))

    def test_real_publishers_prepare_beldex_when_only_facebook_missed_kaspa(self):
        self.assertIsNone(why_swap.next_coin(self.base, DAY))
        artwork = why_swap.approved_artwork(self.source, 8)[0]
        original = why_swap.approved_artwork
        for publisher, path_attr, source in (
            (x, "ROOT", x.why_source), (linkedin, "ROOT", linkedin.why_source),
            (instagram, "ROOT", instagram.why), (telegram, "REPO", telegram.why),
        ):
            with self.subTest(publisher=publisher.__name__), patch.object(publisher, path_attr, self.repo), patch.object(
                    why_swap, "approved_artwork", side_effect=lambda _, index: original(self.source, index)):
                prepared = source(MONDAY, self.repo)
                self.assertIsNotNone(prepared)
                self.assertEqual(prepared[0]["coin_key"], "09-BDX")
                self.assertEqual(prepared[1], artwork)
        self.assertFalse(why_swap.repeat_allowed(self.base, "08-KAS", DAY))

    def test_first_same_day_receipt_pins_selection_and_prevents_duplicate(self):
        self.receipt("telegram", "09-BDX", status="ACCEPTED")
        self.assertEqual(why_swap.next_independent_coin(self.base, DAY, "x"), 8)
        self.assertIsNone(why_swap.next_independent_coin(self.base, DAY, "telegram"))
        self.receipt("instagram", "10-TRX")
        with self.assertRaisesRegex(why_swap.Block, "Conflicting same-day"):
            why_swap.next_independent_coin(self.base, DAY, "linkedin")

    def test_failed_prior_attempt_does_not_advance_the_whole_queue_or_allow_repeat(self):
        self.receipt("instagram", "11-USDC", day="2026-12-12", status="FAILED")
        self.assertEqual(why_swap.next_independent_coin(self.base, DAY, "linkedin"), 8)
        self.assertFalse(why_swap.repeat_allowed(self.base, "11-USDC", DAY))
        self.assertIsNone(why_swap.next_independent_coin(self.base, "2026-12-25", "x"))
