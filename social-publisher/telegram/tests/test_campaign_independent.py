"""No network tests for the independent Telegram campaigns."""
import hashlib, json, sys, tempfile, unittest
from pathlib import Path
from datetime import datetime, date, timedelta
from unittest.mock import patch, MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import campaign_independent as c

MON=datetime(2026,12,7,10,30,tzinfo=c.SAST)
FRI=datetime(2026,12,11,15,0,tzinfo=c.SAST)
PNG=b'\x89PNG\r\n\x1a\nfixture'

class CampaignTests(unittest.TestCase):
    def test_windows(self):
        self.assertEqual(c.due_series(MON),['why-swap'])
        self.assertEqual(c.due_series(MON-timedelta(seconds=1)),[])
        self.assertEqual(c.due_series(MON+timedelta(hours=2)),['why-swap'])
        self.assertEqual(c.due_series(MON.replace(hour=19,minute=50)),['why-swap'])
        self.assertEqual(c.due_series(MON.replace(hour=19,minute=51)),[])
        self.assertEqual(c.due_series(MON-timedelta(days=1)),[])
        self.assertEqual(c.due_series(FRI),['why-swap','weekly-gainers'])
        self.assertEqual(c.due_series(FRI+timedelta(hours=2)),['why-swap','weekly-gainers'])
        self.assertEqual(c.due_series(FRI-timedelta(days=1)),['why-swap'])
    def test_campaign_date_sequence_without_facebook(self):
        self.assertEqual(c.campaign_index(MON.date(),14),3)
        self.assertEqual(c.campaign_index(FRI.date(),14),7)
        self.assertEqual(c.campaign_index(date(2026,12,14),14),8)
        self.assertEqual(c.campaign_index(date(2026,12,21),14),13)
        self.assertIsNone(c.campaign_index(date(2026,12,22),14))
        self.assertIsNone(c.campaign_index(date(2026,12,12),14))
        self.assertIsNone(c.campaign_index(date(2026,12,25),19))
        self.assertEqual(c.campaign_index(date(2026,12,28),19),17)
        self.assertEqual(c.campaign_index(date(2026,12,29),19),18)
        self.assertIsNone(c.campaign_index(date(2027,1,1),19))
    def test_approved_monday_artwork_and_footer(self):
        # Real approved source renderer; no Facebook or Telegram calls.
        from why_swap import QUEUE, approved_artwork
        with tempfile.TemporaryDirectory() as temp:
            # Isolate receipt history while still verifying actual approved production artwork.
            root=Path(temp)
            actual=c.REPO/'docs/why-swap'
            (root/'docs/why-swap').mkdir(parents=True)
            with patch.object(c,'REPO',root), patch('why_swap.approved_artwork',side_effect=lambda _,index:approved_artwork(actual,index)):
                audit,png=c.why(MON,root)
                receipt=root/'docs/why-swap/telegram-publications/2026-12-07.json'
                receipt.parent.mkdir()
                receipt.write_text(json.dumps({'coin_key':'04-ZEC'}))
                with self.assertRaises(c.Block): c.why(MON,root)
        self.assertEqual(audit['coin_key'],'04-ZEC')
        import re
        self.assertEqual(len(re.findall(r'(?m)^[1-4]\. ',audit['caption'])),4)
        self.assertIn('no-KYC options',audit['caption'])
        self.assertIn('private swaps where available',audit['caption'])
        self.assertIn('https://x.com/CoinoSwap',c.make_caption(audit['caption']))
        self.assertEqual(png,approved_artwork(c.REPO/'docs/why-swap',3)[0])
        from buffer_linkedin.why_swap_caption import educational_why_swap, educational_hook, EDUCATION
        from campaign_urls import campaign_url
        import html
        for ticker,name,_ in QUEUE:
            for offset in range(12):
                day=MON.date()+timedelta(days=offset)
                raw=educational_why_swap(ticker,name,day,'telegram')
                rendered=c.make_caption(raw,series='why-swap',ticker=ticker,day=day)
                expected=campaign_url('telegram','why-swap',day,ticker)
                self.assertEqual(rendered.count('href="'+html.escape(expected,quote=True)+'"'),2)
                self.assertTrue(raw.startswith(educational_hook(ticker,day)+'\\n\\n'))
                for i,fact in enumerate(EDUCATION[ticker][4],1):
                    self.assertIn(f"{i}. {fact}.",html.unescape(rendered))
                self.assertIn('no-KYC options',rendered)
                self.assertIn('private swaps where available',rendered)
                self.assertTrue(('3,100+ trading pairs' in rendered)!=('No CoinoSwap account registration needed to swap' in rendered))
                self.assertIn('https://x.com/CoinoSwap',rendered)
                self.assertIn('https://www.youtube.com/@coinoswap',rendered)
                self.assertIn('https://medium.com/@CoinoSwap',rendered)
                self.assertEqual(len(re.findall(r'(?m)^[1-4]\. ',rendered)),4)
                self.assertLessEqual(len(re.findall(r'(?<!\S)#[A-Za-z0-9_]+',rendered)),5)
                visible=html.unescape(re.sub(r'<[^>]+>','',rendered))
                self.assertLessEqual(len(visible.encode('utf-16-le'))//2,1024)
    def test_weekly_freshness(self):
        a=dict(status='VALIDATED',date_sast=FRI.date().isoformat(),image_sha256=hashlib.sha256(PNG).hexdigest(),
               caption='Weekly Top Gainers',prepared_at_sast=FRI.isoformat(),coins=[dict(quote_updated_at=FRI.isoformat())])
        self.assertIn('Weekly Top Gainers',c.check_source('weekly-gainers',a,PNG,FRI))
        with self.assertRaises(c.Block): c.check_source('weekly-gainers',a,PNG,FRI+timedelta(minutes=16))
        with self.assertRaises(c.Block): c.check_source('weekly-gainers',a,b'bad',FRI)
    def test_remote_reservation_blocks_send(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(c,'REPO',Path(temp)), patch.object(c.subprocess,'run',return_value=MagicMock(returncode=0)):
            with self.assertRaises(c.Block): c.missing('why-swap',MON.date().isoformat())
    def test_existing_receipt_skips_even_without_facebook(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(c,'REPO',Path(temp)):
            path=Path(temp)/'docs/why-swap/telegram-publications/2026-12-07.json'
            path.parent.mkdir(parents=True); path.write_text('{}')
            self.assertFalse(c.missing('why-swap','2026-12-07'))

if __name__=='__main__': unittest.main()
