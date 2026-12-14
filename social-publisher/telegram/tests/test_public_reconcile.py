import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "telegram_public_reconcile",
    Path(__file__).resolve().parents[1] / "public_reconcile.py",
)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


def post(message_id, stamp, text, photo=True):
    photo_html = '<a class="tgme_widget_message_photo_wrap" href="/photo"></a>' if photo else ""
    return (
        f'<div class="tgme_widget_message" data-post="coinoswap/{message_id}">'
        f'<time datetime="{stamp}"></time>'
        f'<div class="tgme_widget_message_text js-message_text">{text}</div>'
        f'{photo_html}</div>'
    )


class PublicReadbackTests(unittest.TestCase):
    def test_finds_today_daily_prices_photo(self):
        html = '<html><body>' + post(
            214, "2026-12-14T12:51:00+00:00",
            "Your 14 December crypto market check 📊"
        ) + '</body></html>'
        result = r.parse_channel_html(html, "2026-12-14")
        self.assertEqual(result["message_id"], 214)
        self.assertTrue(result["has_photo"])
        self.assertEqual(result["published_at_sast"], "2026-12-14T14:51:00+02:00")

    def test_returns_absent_when_today_posts_are_visible_but_no_daily_prices(self):
        html = '<html><body>' + post(
            213, "2026-12-14T12:30:00+00:00", "Why swap Zcash on CoinoSwap?"
        ) + '</body></html>'
        self.assertIsNone(r.parse_channel_html(html, "2026-12-14"))

    def test_returns_absent_when_latest_post_is_yesterday(self):
        html = '<html><body>' + post(
            212, "2026-12-13T10:46:00+00:00", "Your 13 December crypto market check"
        ) + '</body></html>'
        self.assertIsNone(r.parse_channel_html(html, "2026-12-14"))

    def test_same_caption_without_photo_blocks_resend(self):
        html = '<html><body>' + post(
            214, "2026-12-14T12:51:00+00:00",
            "Your 14 December crypto market check", photo=False
        ) + '</body></html>'
        with self.assertRaises(r.PublicChannelUnavailable):
            r.parse_channel_html(html, "2026-12-14")

    def test_truncated_preview_with_today_oldest_post_blocks_absence_claim(self):
        rows = []
        for i in range(20):
            rows.append(post(
                220 - i, f"2026-12-14T{12 + (i // 60):02d}:{i % 60:02d}:00+00:00",
                "A different CoinoSwap channel update"
            ))
        with self.assertRaises(r.PublicChannelUnavailable):
            r.parse_channel_html('<html><body>' + ''.join(rows) + '</body></html>', "2026-12-14")

    def test_empty_or_unverifiable_page_blocks(self):
        with self.assertRaises(r.PublicChannelUnavailable):
            r.parse_channel_html("<html><body>CoinoSwap</body></html>", "2026-12-14")


if __name__ == "__main__":
    unittest.main()
