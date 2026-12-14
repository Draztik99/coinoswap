import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from post_catalog import campaign_key


class PostCatalogTests(unittest.TestCase):
    def test_medium_why_swap_caption_without_url_is_classified(self):
        caption = (
            "What makes Beldex different from transparent blockchains?\n\n"
            "(It starts with what a transaction reveals.)\n\n"
            "Here's what makes Beldex ($BDX) interesting:\n\n"
            "1. Ring signatures obscure the sender.\n"
            "2. Stealth addresses protect recipient information.\n"
            "3. RingCT conceals transaction amounts.\n"
            "4. Privacy-focused applications extend the ecosystem.\n\n"
            "Compare exchange offers on CoinoSwap.\n"
            "Explore CoinoSwap at coinoswap.com."
        )
        self.assertEqual(campaign_key({"caption": caption}), "why_swap")

    def test_legacy_utm_why_swap_caption_remains_classified(self):
        caption = (
            "Here's what makes Beldex ($BDX) interesting:\n\n"
            "https://www.coinoswap.com/?to=bdx&utm_source=instagram"
            "&utm_medium=social&utm_campaign=why_swap&utm_content=bdx_20261214"
        )
        self.assertEqual(campaign_key({"caption": caption}), "why_swap")

    def test_daily_and_weekly_classification_remain_unchanged(self):
        self.assertEqual(campaign_key({"caption": "Your daily crypto price check"}), "daily_rates")
        self.assertEqual(campaign_key({"caption": "CoinoSwap Weekly Top Gainers"}), "weekly_gainers")


if __name__ == "__main__":
    unittest.main()
