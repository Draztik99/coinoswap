"""Exercise actual LinkedIn caption generator without a live post."""
import runpy
import re
import unittest
from datetime import datetime
from unittest.mock import patch
from campaign_urls import campaign_url
from cta import select_cta

NOW=datetime.fromisoformat('2026-12-18T15:00:00+02:00')

class LinkedInCaption(unittest.TestCase):
    def test_three_series(self):
        m=runpy.run_path('social-publisher/buffer_linkedin/publisher.py',run_name='linkedin_module')
        from why_swap import caption
        import weekly_gainers
        from campaign_hashtags import campaign_hashtags
        context=dict(coins={symbol:{'change_24h':change,'change_1h':-1,'change_7d':-10}
                     for symbol,change in [('BTC',-2),('ETH',-3),('XMR',-15)]},
                     fear_greed={'value':9,'classification':'Extreme Fear'})
        coins=[dict(name='Coin '+str(i),symbol='C'+str(i),gain=i) for i in range(1,6)]
        cases=[('daily-rates',{},context,None),
               ('why-swap',dict(coin_key='05-XLM',caption=caption(4,NOW.date(),platform='linkedin')),None,'XLM'),
               ('weekly-gainers',dict(coins=coins,caption=weekly_gainers.caption(coins,NOW.date())),None,None)]
        for series,audit,ctx,ticker in cases:
            text=m['linkedin_caption'](series,audit,ctx,NOW)
            self.assertIn(campaign_url('linkedin',series,NOW.date(),ticker),text)
            self.assertNotIn('\n\n\n',text)
            self.assertLessEqual(len(re.findall(r'(?<!\S)#[A-Za-z0-9_]+',text)),5)
            if series=='why-swap':
                self.assertIn('Swap for XLM:',text)
                self.assertIn('#XLM',text)
                self.assertNotIn('#ETH',text)
                self.assertEqual(len(re.findall(r'(?m)^[1-4]\. ',text)),4)
            elif series=='daily-rates':
                self.assertIn('#XMR',text)
                self.assertNotIn('#BTC',text)
            else:
                self.assertIn(select_cta(NOW.date(),'facebook',series),text)
                self.assertEqual(text.split('\n\n')[-1],'#C1 #C2 #C3 #C4 #C5')
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='linkedin',day=NOW.date(),evidence=[]),'#XLM #Stellar #CrossBorderPayments #CryptoPayments')

    def test_why_swap_benefit_rotation_all_assets(self):
        from datetime import timedelta
        from why_swap import QUEUE, coin_key
        from post_catalog import campaign_key
        from buffer_linkedin.why_swap_caption import TRANSITIONS, EDUCATION, educational_hook, NUMERICAL_HOOKS
        m=runpy.run_path('social-publisher/buffer_linkedin/publisher.py',run_name='linkedin_module')
        variants=set()
        for index,(ticker,name,_) in enumerate(QUEUE):
            for offset in range(6):
                now=NOW+timedelta(days=offset)
                text=m['linkedin_caption']('why-swap',dict(coin_key=coin_key(index)),None,now)
                self.assertIn(name,text)
                hook,rehook,context,contrast,facts,_=EDUCATION[ticker]
                hook=educational_hook(ticker,now.date())
                expected=f"{hook}\n\n{rehook}\n\n{context}\n\n{contrast}\n\nHere's what makes {name} (${ticker}) interesting:\n\n"+"\n".join(f"{i}. {fact}." for i,fact in enumerate(facts,1))
                self.assertTrue(text.startswith(expected+'\n\n'))
                self.assertNotIn('✅',text)
                self.assertIn('$'+ticker,text)
                self.assertIn(campaign_url('linkedin','why-swap',now.date(),ticker),text)
                self.assertEqual(text.count('https://'),1)
                self.assertIn('no-KYC options',text)
                self.assertIn('private swaps where available',text)
                self.assertEqual(len(re.findall(r'(?m)^[1-4]\. ',text)),4)
                self.assertNotIn('3,000+ cryptocurrencies',text)
                self.assertTrue(('3,100+ trading pairs' in text) != ('No CoinoSwap account registration needed to swap' in text))
                self.assertEqual(campaign_key({'caption':text}),'why_swap')
                self.assertLessEqual(len(text.splitlines()[0].split()),10)
                self.assertLessEqual(len(re.findall(r'(?<!\S)#[A-Za-z0-9_]+',text)),5)
                self.assertLess(len(text),3000)
                variants.add(next(t for t in TRANSITIONS if t.format(ticker=ticker,name=name) in text))
        self.assertEqual(len(variants),len(TRANSITIONS))
        from datetime import date
        for ticker,hook in NUMERICAL_HOOKS.items():
            self.assertEqual(educational_hook(ticker,date(2026,12,21)),hook)
            self.assertEqual(educational_hook(ticker,date(2026,12,22)),EDUCATION[ticker][0])

    def test_kaspa_reference_and_duplicate_guard(self):
        # Load the real entry point first, which sets up the same module paths as CI/live.
        m=runpy.run_path('social-publisher/buffer_linkedin/publisher.py',run_name='linkedin_module')
        from buffer_linkedin.why_swap_caption import linkedin_why_swap
        from post_catalog import campaign_key
        duplicate=m['duplicate']
        day=NOW.date()
        text=linkedin_why_swap('KAS','Kaspa',day)
        reference=("What makes Kaspa different from traditional blockchains?\n\n"
                   "(It starts with how transactions are processed.)\n\n"
                   "Most traditional blockchains process blocks sequentially.\n\n"
                   "Kaspa takes a different approach.\n\n"
                   "Here's what makes Kaspa ($KAS) interesting:\n\n"
                   "1. BlockDAG architecture.\n2. Parallel block processing.\n"
                   "3. Fast transaction confirmations.\n4. Proof-of-work consensus.")
        self.assertTrue(text.startswith(reference))
        self.assertEqual(campaign_key({'caption':text}),'why_swap')
        self.assertEqual(campaign_key({'caption':text.replace('www.coinoswap.com','www.example.com')}),'other')
        post={'text':text,'status':'sent','sentAt':NOW.isoformat()}
        self.assertTrue(duplicate([post],text+' different copy','why-swap',day.isoformat()))
