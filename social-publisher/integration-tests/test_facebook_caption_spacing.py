"""Facebook caption spacing regression tests. No network or publication."""
from datetime import date, timedelta
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / p) for p in ('social-publisher','social-publisher/live','daily-rates','weekly-gainers')]
from cta import select_cta
from campaign_urls import campaign_url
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
            self.assertEqual(len(paragraphs),5)
            self.assertIn('#CryptoMarket',paragraphs[4].split())
            self.assertLessEqual(len(paragraphs[4].split()),5)
            self.assertNotIn('#BTC',paragraphs[4])
            self.assertNotIn('#ETH',paragraphs[4])
            self.assertEqual(paragraphs[1],caption_intro(day))
            self.assertEqual(paragraphs[2],select_cta(day,'facebook','daily-rates'))
            self.assertEqual(paragraphs[3],'👉 '+campaign_url('facebook','daily-rates',day))

    def test_historical_v7_why_swap_coin_and_cta(self):
        for offset in range(12):
            day = date(2026,12,7) + timedelta(days=offset)
            for index, (_, _, hook) in enumerate(why_swap.QUEUE):
                p = why_swap.caption(index,day,format_version=7).split('\n\n')
                self.assertEqual(len(p),6)
                self.assertEqual(p[1],why_swap.asset_intro(why_swap.QUEUE[index][0],day))
                self.assertEqual(why_swap.caption(index,day,format_version=5).split('\n\n')[1],hook)
                self.assertEqual(len(p[2].splitlines()),4)
                self.assertEqual(p[2].splitlines(),['✅ '+line for line in why_swap.features(why_swap.QUEUE[index][0],day,'facebook')])
                self.assertNotIn('depending on',why_swap.caption(index,day,format_version=7))
                self.assertEqual(p[3],select_cta(day,'facebook','why-swap'))
                self.assertEqual(p[4],'Swap for '+why_swap.QUEUE[index][0]+': '+campaign_url('facebook','why-swap',day,why_swap.QUEUE[index][0]))
                self.assertLessEqual(len(p[5].split()),5)
                self.assertIn('#'+why_swap.QUEUE[index][0],p[5].split())

    def test_full_educational_why_swap_all_assets(self):
        from buffer_linkedin.why_swap_caption import EDUCATION, educational_hook, educational_cta
        import re
        for offset in range(60):
            day=date(2026,12,14)+timedelta(days=offset)
            for index,(ticker,name,_) in enumerate(why_swap.QUEUE):
                text=why_swap.caption(index,day)
                _,rehook,context,contrast,facts,_=EDUCATION[ticker]
                opening=f"{educational_hook(ticker,day)}\n\n{rehook}\n\n{context}\n\n{contrast}\n\nHere's what makes {name} (${ticker}) interesting:\n\n"
                points="\n".join(f"{i}. {fact}." for i,fact in enumerate(facts,1))
                self.assertTrue(text.startswith(opening+points+"\n\n"))
                self.assertIn(educational_cta(ticker,name,day,'facebook'),text)
                self.assertIn(campaign_url('facebook','why-swap',day,ticker),text)
                self.assertEqual(text.count('https://'),1)
                self.assertIn('no-KYC options',text)
                self.assertIn('private swaps where available',text)
                self.assertTrue(('3,100+ trading pairs' in text)!=('No CoinoSwap account registration needed to swap' in text))
                self.assertNotIn('✅',text)
                self.assertLessEqual(len(re.findall(r'(?<!\S)#[A-Za-z0-9_]+',text)),5)
                self.assertEqual(why_swap.pinned_caption({'caption_format_version':8},index,day),text)
                old=why_swap.caption(index,day,format_version=7)
                self.assertEqual(why_swap.pinned_caption({'caption_format_version':7},index,day),old)
                self.assertNotEqual(old,text)
                feed={'data':[{'id':why_swap.COINOSWAP_PAGE_ID+'_123','created_time':day.isoformat()+'T10:30:00+02:00','message':text}]}
                with self.assertRaises(why_swap.Block):
                    why_swap.check_feed(feed,day.isoformat())

    def test_four_unique_feature_sets_per_day(self):
        from collections import Counter
        start=date(2026,12,8)
        counts=Counter()
        previous=None
        for offset in range(11):
            day=start+timedelta(days=offset)
            sets=[]
            for platform in why_swap.FEATURE_PLATFORMS:
                selected=why_swap.features('XLM',day,platform)
                self.assertEqual(len(set(selected)),4)
                self.assertNotIn('No-KYC swap options',selected)
                self.assertFalse(any('depending on' in f for f in selected))
                self.assertLessEqual(sum('Compare' in f for f in selected),1)
                self.assertEqual(selected,why_swap.features('XLM',day,platform))
                counts.update(selected)
                sets.append(frozenset(selected))
                if platform!='x':
                    lines=why_swap.caption(4,day,platform,format_version=7).split('\n\n')[2].splitlines()
                    self.assertEqual(lines,['✅ '+f for f in selected])
            self.assertEqual(len(set(sets)),5)
            if previous is not None:
                self.assertTrue(all(a!=b for a,b in zip(previous,sets)))
            previous=sets
        self.assertEqual(len(counts),8)
        self.assertEqual(len(why_swap.FEATURE_SETS),55)

    def test_weekly_rankings_cta_link_and_tags(self):
        coins = [dict(name=f'Coin {i}',symbol=f'C{i}',gain=i) for i in range(1,6)]
        for offset in range(12):
            day = date(2026,12,11) + timedelta(days=offset)
            p = weekly_gainers.caption(coins,day).split('\n\n')
            self.assertEqual(len(p),5)
            self.assertEqual(len(p[1].splitlines()),5)
            self.assertEqual(p[2],select_cta(day,'facebook','weekly-gainers'))
            self.assertEqual(p[3],'👉 '+campaign_url('facebook','weekly-gainers',day))
            self.assertEqual(p[4].split(),['#C1','#C2','#C3','#C4','#C5'])
            self.assertIn(p[2]+'\n👉 https://www.coinoswap.com/\n#',weekly_gainers.caption(coins,day,format_version=2))

if __name__ == '__main__':
    unittest.main()
