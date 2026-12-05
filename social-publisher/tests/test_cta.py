import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cta import select_cta, adapt_caption, CTA_VARIANTS


class SharedCtaTests(unittest.TestCase):
    def test_stable_daily_and_weekly_rotation(self):
        start = date(2026, 12, 5)
        for platform in ('facebook', 'telegram', 'instagram', 'x'):
            for series in ('daily-rates', 'why-swap', 'weekly-gainers'):
                choices = [select_cta(start + timedelta(days=i), platform, series) for i in range(40)]
                self.assertTrue(all(a != b for a, b in zip(choices, choices[1:])))
                self.assertEqual(choices[0], select_cta(start.isoformat(), platform, series))
                weekly = [select_cta(start + timedelta(weeks=i), platform, series) for i in range(12)]
                self.assertGreater(len(set(weekly)), 1)
    def test_facebook_telegram_and_instagram_can_use_different_wording(self):
        for i in range(30):
            day = date(2026, 12, 5) + timedelta(days=i)
            for series in ('daily-rates','why-swap','weekly-gainers'):
                self.assertEqual(len({select_cta(day, p, series) for p in ('facebook','telegram','instagram')}),3)
                self.assertLessEqual(len(select_cta(day,'x',series)),60)
    def test_changes_only_recorded_cta_and_preserves_hashtags(self):
        original=CTA_VARIANTS[0]
        text='Why swap ZEC?\n\nFeatures.\n\n'+original+'\n\n👉 https://www.coinoswap.com/\n\n#ZEC #CoinoSwap'
        adapted=adapt_caption(text,'2026-12-06','telegram','why-swap',original_cta=original)
        self.assertEqual(adapted,text.replace(original,select_cta('2026-12-06','telegram','why-swap')))
    def test_legacy_source_ctas_remain_supported(self):
        why='Features\n\n🔄 Ready to swap ZEC? Visit https://www.coinoswap.com\n\n#ZEC'
        weekly='Five winners\n\nCompare swap offers at coinoswap.com\n#Crypto'
        self.assertTrue(adapt_caption(why,'2026-12-06','telegram','why-swap').endswith('#ZEC'))
        self.assertTrue(adapt_caption(weekly,'2026-12-06','telegram','weekly-gainers').endswith('#Crypto'))
    def test_missing_or_ambiguous_source_is_rejected(self):
        for text in ('wrong caption','same same'):
            with self.assertRaises(ValueError):
                adapt_caption(text,'2026-12-06','telegram','why-swap',original_cta='same')

if __name__=='__main__': unittest.main()
