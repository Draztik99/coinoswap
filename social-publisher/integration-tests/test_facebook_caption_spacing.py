"""Facebook caption spacing regression tests. No network or publication."""
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ('social-publisher','social-publisher/live','daily-rates','weekly-gainers')]
from cta import select_cta
from prepare_rates import facebook_caption, caption_intro
import why_swap
import weekly_gainers

class FacebookCaptionSpacing(unittest.TestCase):
    def test_reported_example(self):
        self.assertIn(
            'Compare your options without hopping between exchanges.\n\n'
            'With CoinoSwap, compare multiple exchange providers, explore competitive offers and find the swap option that works for you.',
            facebook_caption(date(2026,12,6)))

    def test_all_rotating_daily_captions(self):
        for offset in range(60):
            day = date(2026,12,6) + timedelta(days=offset)
            paragraphs = facebook_caption(day).strip().split('\n\n')
            self.assertEqual(len(paragraphs),4)
            self.assertEqual(paragraphs[1],caption_intro(day))
            self.assertEqual(paragraphs[2],select_cta(day,'facebook','daily-rates'))
            self.assertEqual(paragraphs[3],'👉 coinoswap.com')

    def test_every_why_swap_coin_and_cta(self):
        for offset in range(12):
            day = date(2026,12,7) + timedelta(days=offset)
            for index, (_, _, hook) in enumerate(why_swap.QUEUE):
                p = why_swap.caption(index,day).split('\n\n')
                self.assertEqual(len(p),6)
                self.assertEqual(p[1],hook)
                self.assertEqual(len(p[2].splitlines()),6)
                self.assertEqual(p[2].splitlines(),['✅ '+line for line in why_swap.features(why_swap.QUEUE[index][0])])
                self.assertNotIn('depending on',why_swap.caption(index,day))
                self.assertEqual(p[3],select_cta(day,'facebook','why-swap'))
                self.assertEqual(p[4],'👉 https://www.coinoswap.com/')
                self.assertTrue(p[5].startswith('#'))

    def test_weekly_rankings_cta_link_and_tags(self):
        coins = [dict(name=f'Coin {i}',symbol=f'C{i}',gain=i) for i in range(1,6)]
        for offset in range(12):
            day = date(2026,12,11) + timedelta(days=offset)
            p = weekly_gainers.caption(coins,day).split('\n\n')
            self.assertEqual(len(p),5)
            self.assertEqual(len(p[1].splitlines()),5)
            self.assertEqual(p[2],select_cta(day,'facebook','weekly-gainers'))
            self.assertEqual(p[3],'👉 https://www.coinoswap.com/')
            self.assertTrue(p[4].startswith('#'))
            self.assertIn(p[2]+'\n👉 https://www.coinoswap.com/\n#',weekly_gainers.caption(coins,day,format_version=2))

if __name__ == '__main__':
    unittest.main()
