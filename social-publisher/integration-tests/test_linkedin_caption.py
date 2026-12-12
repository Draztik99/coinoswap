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
                self.assertEqual(text.count('✅ '),4)
            elif series=='daily-rates':
                self.assertIn('#XMR',text)
                self.assertNotIn('#BTC',text)
            else:
                self.assertIn(select_cta(NOW.date(),'facebook',series),text)
                self.assertEqual(text.split('\n\n')[-1],'#C1 #C2 #C3 #C4 #C5')
        self.assertEqual(campaign_hashtags('why-swap',ticker='XLM',platform='linkedin',day=NOW.date(),evidence=[]),'#XLM #Stellar #CrossBorderPayments #CryptoPayments')
