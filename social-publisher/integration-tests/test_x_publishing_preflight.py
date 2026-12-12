"""Run the exact offline X publishing gate in CI under both URL configurations."""
import unittest
from unittest.mock import patch
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'social-publisher'))

class XPublishingPreflight(unittest.TestCase):
    def test_weekly_cta_rotation(self):
        from datetime import date, timedelta
        from cta import select_cta, WEEKLY_GAINERS_CTAS, PLATFORM_OFFSETS
        start = date(2026, 12, 18)
        self.assertEqual(len(set(WEEKLY_GAINERS_CTAS)), 5)
        for platform in PLATFORM_OFFSETS:
            actual = [select_cta(start + timedelta(weeks=i), platform, 'weekly-gainers') for i in range(10)]
            self.assertEqual(actual, list(WEEKLY_GAINERS_CTAS) * 2)

    def test_direct_and_tracked_urls(self):
        from campaign_urls import direct_campaign_url
        for cfg in ({},{'origin':'https://coinoswap-link-tracker.example.workers.dev','platforms':['x']}):
            with self.subTest(config=cfg), patch('campaign_urls.tracker_config',return_value=cfg):
                self.verify_gate()

    def verify_gate(self):
        import runpy
        from unittest.mock import patch
        from datetime import datetime,timedelta
        m=runpy.run_path('social-publisher/buffer_x/publisher.py',run_name='x_module')
        api=m['XChannel']('offline-test')
        start=datetime.fromisoformat('2026-12-07T12:00:00+02:00')
        for offset in range(60):
            now=start+timedelta(days=offset)
            p=m['x_caption']('daily-rates',{'display_prices':{'BTC':'$123,456.78','ETH':'$12,345.67','XMR':'$1,234.56'}},None,now)
            assert m['weighted_length'](p)<=280 and m['campaign_url']('x','daily-rates',now.date()) in p
            assert p.count('#') <= 1 and all('$'+ticker in p for ticker in ('BTC','ETH','XMR'))
            from why_swap import QUEUE
            for ticker,name,_ in QUEUE:
                p=m['x_caption']('why-swap',{'coin_name':name,'ticker':ticker},None,now)
                assert m['weighted_length'](p)<=280 and p.count('✅ ')==4 and 'No-KYC swap options' not in p and 'depending on' not in p
                from why_swap import features, asset_intro
                link='https://x.com/CoinoSwap/status/2129868067475706206'
                p=m['x_caption']('why-swap',{'coin_name':name,'ticker':ticker,'related_post_url':link},None,now)
                assert m['weighted_length'](p)<=280 and link in p and m['campaign_url']('x','why-swap',now.date(),ticker) in p
                assert 'Previous Why Swap:' not in p and p.endswith('\n\n'+link)
                assert '\n\n'+asset_intro(ticker,now.date())+'\n\n' in p
                assert '\n\n\n' not in p
                assert p.count('#') <= 1
                assert '
                assert '\n'.join('✅ '+f for f in features(ticker,now.date(),'x',compact=True)) in p
                assert p.count('✅ ')==4 and all('✅ '+feature in p for feature in features(ticker,now.date(),'x',compact=True))
            p=m['x_caption']('weekly-gainers',{'coins':[{'symbol':'LONGTICKER'*4,'gain':1234.5}]*5},None,now)
            assert m['weighted_length'](p)<=280 and m['campaign_url']('x','weekly-gainers',now.date()) in p
            from cta import select_cta
            assert select_cta(now.date(),'x','weekly-gainers') in p
            assert p.count('#') <= 1
        import tempfile,json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            receipt=dict(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',platform='x',provider='Buffer',channel_id=m['CHANNEL_ID'],organization_id=m['ORG_ID'],campaign_key='why_swap',date_sast='2026-12-07',published_at_sast='2026-12-07T11:18:13+02:00',coin_key='04-ZEC',buffer_post_id='buffer123',source_image_sha256='a'*64,public_url='https://twitter.com/CoinoSwap/status/2129868067475706206')
            (root/'2026-12-07.json').write_text(json.dumps(receipt))
            now=start+timedelta(days=1)
            assert m['related_why_post'](root,now,'05-XLM')==link
            assert m['related_why_post'](root,now,'04-ZEC') is None
            assert m['related_why_post'](root,start,'05-XLM') is None
            newer=dict(receipt,date_sast='2026-12-08',published_at_sast='2026-12-08T10:30:00+02:00',coin_key='05-XLM',public_url='https://x.com/Other/status/123')
            (root/'2026-12-08.json').write_text(json.dumps(newer))
            assert m['related_why_post'](root,start+timedelta(days=2),'06-TON')==link
            (root/'2026-12-07.json').write_text(json.dumps(dict(receipt,status='ACCEPTED')))
            assert m['related_why_post'](root,now,'05-XLM') is None

        with patch.object(api,'graphql',return_value={'createPost':{'post':{'id':'draft123'}}}) as call:
            api.create({'id':m['CHANNEL_ID']},'Private test','asset123',draft=True)
            inp=call.call_args.args[1]['input']
            assert inp['saveToDraft'] and inp['mode']=='addToQueue'
            api.create({'id':m['CHANNEL_ID']},'Live test','asset123')
            inp=call.call_args.args[1]['input']
            assert not inp['saveToDraft'] and inp['mode']=='shareNow' and inp['schedulingType']=='automatic'

if __name__=='__main__':
    unittest.main()
+ticker in p
                assert 'Swap for '+ticker+': '+m['campaign_url']('x','why-swap',now.date(),ticker) in p
                assert '\n'.join('✅ '+f for f in features(ticker,now.date(),'x',compact=True)) in p
                assert p.count('✅ ')==4 and all('✅ '+feature in p for feature in features(ticker,now.date(),'x',compact=True))
            p=m['x_caption']('weekly-gainers',{'coins':[{'symbol':'LONGTICKER'*4,'gain':1234.5}]*5},None,now)
            assert m['weighted_length'](p)<=280 and m['campaign_url']('x','weekly-gainers',now.date()) in p
            from cta import select_cta
            assert select_cta(now.date(),'x','weekly-gainers') in p
            assert p.count('#') <= 1
        import tempfile,json
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            receipt=dict(status='PUBLISHED',verification='BUFFER_AUTOMATIC_SENT_READBACK',platform='x',provider='Buffer',channel_id=m['CHANNEL_ID'],organization_id=m['ORG_ID'],campaign_key='why_swap',date_sast='2026-12-07',published_at_sast='2026-12-07T11:18:13+02:00',coin_key='04-ZEC',buffer_post_id='buffer123',source_image_sha256='a'*64,public_url='https://twitter.com/CoinoSwap/status/2129868067475706206')
            (root/'2026-12-07.json').write_text(json.dumps(receipt))
            now=start+timedelta(days=1)
            assert m['related_why_post'](root,now,'05-XLM')==link
            assert m['related_why_post'](root,now,'04-ZEC') is None
            assert m['related_why_post'](root,start,'05-XLM') is None
            newer=dict(receipt,date_sast='2026-12-08',published_at_sast='2026-12-08T10:30:00+02:00',coin_key='05-XLM',public_url='https://x.com/Other/status/123')
            (root/'2026-12-08.json').write_text(json.dumps(newer))
            assert m['related_why_post'](root,start+timedelta(days=2),'06-TON')==link
            (root/'2026-12-07.json').write_text(json.dumps(dict(receipt,status='ACCEPTED')))
            assert m['related_why_post'](root,now,'05-XLM') is None

        with patch.object(api,'graphql',return_value={'createPost':{'post':{'id':'draft123'}}}) as call:
            api.create({'id':m['CHANNEL_ID']},'Private test','asset123',draft=True)
            inp=call.call_args.args[1]['input']
            assert inp['saveToDraft'] and inp['mode']=='addToQueue'
            api.create({'id':m['CHANNEL_ID']},'Live test','asset123')
            inp=call.call_args.args[1]['input']
            assert not inp['saveToDraft'] and inp['mode']=='shareNow' and inp['schedulingType']=='automatic'

if __name__=='__main__':
    unittest.main()
