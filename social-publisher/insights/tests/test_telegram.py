import json
from pathlib import Path
import sys
import tempfile
import unittest
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from telegram_collector import collect, public_views, public_reactions, load_telegram_receipts
from dashboard import load_posts, render
from model import AnalyticsError, FIELDS, SAST
from cloudflare_build import csv_report

NOW=datetime(2026,12,5,18,tzinfo=SAST)
HTML='<div data-post="coinoswap/197"><span class="tgme_widget_message_views">12</span></div>'

class TelegramMonitoringTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(); self.addCleanup(self.t.cleanup)
        self.root=Path(self.t.name); self.docs=self.root/'docs'
        self.folder=self.docs/'daily-rates/telegram-publications';self.folder.mkdir(parents=True)
        self.receipt=dict(status='PUBLISHED',platform='telegram',provider_post_id=197,
            verification='TELEGRAM_SEND_RESPONSE',date_sast='2026-12-05',published_at_sast='2026-12-05T17:03:57+02:00',
            public_url='https://t.me/coinoswap/197',mode='MANUAL_TELEGRAM_TEST')
        (self.folder/'2026-12-05.json').write_text(json.dumps(self.receipt))
        self.snapshots=self.docs/'social-analytics/snapshots'
    def test_public_reactions_scope_and_paid_exclusion(self):
        chips='<span class="tgme_reaction"><i class="emoji"><b>👍</b></i>3</span><span class="tgme_reaction"><tg-emoji emoji-id="123"></tg-emoji>2</span><span class="tgme_reaction"><i class="icon icon-telegram-stars"></i>999</span>'
        html='<div class="tgme_widget_message" data-post="coinoswap/197">'+chips+'</div>'
        other='<div class="tgme_widget_message" data-post="other/198">'+chips+'</div>'
        self.assertEqual(public_reactions(html+other),{'197':5})
        self.assertEqual(public_reactions(html+html),{})
        self.assertEqual(public_reactions(html.replace('>3</span>','>3K</span>')),{})
        self.assertEqual(public_reactions('<div class="tgme_widget_message" data-post="coinoswap/197"></div>'),{})
        result=collect(docs=self.docs,output=self.snapshots/'telegram',now=NOW,fetch=lambda pid:HTML,fetch_feed=lambda:html)
        self.assertEqual(result['reaction_posts'],1)
        post=load_posts(facebook_receipts=self.docs/'daily-rates/facebook-publications',snapshots=self.snapshots)[0]
        self.assertEqual(post['metrics']['reactions'],5)
        self.assertIsNone(post['metrics']['shares'])
        self.assertIn('Public reactions',render(posts=[post],now=NOW))
    def test_parses_exact_and_rounded_public_counts(self):
        self.assertEqual(public_views(HTML,'197'),(12,'12'))
        self.assertEqual(public_views(HTML.replace('12</span>','1.2K</span>'),'197'),(1200,'1.2K'))
        self.assertEqual(public_views(HTML.replace('12</span>','0</span>'),'197'),(0,'0'))
    def test_wrong_post_unknown_or_multiple_counters_are_not_zero(self):
        for bad in (HTML.replace('/197','/198'),HTML.replace('12</span>','unknown</span>'),HTML+HTML):
            with self.assertRaises(AnalyticsError): public_views(bad,'197')
    def test_pending_receipt_shown_without_fabricated_metrics(self):
        posts=load_posts(facebook_receipts=self.docs/'daily-rates/facebook-publications',snapshots=self.snapshots)
        self.assertEqual(len(posts),1); self.assertEqual(posts[0]['platform'],'telegram')
        self.assertTrue(all(v is None for v in posts[0]['metrics'].values()))
        page=render(posts=posts,now=NOW)
        self.assertIn('<h3>Telegram</h3>',page)
        self.assertIn('Manual / test',page);self.assertIn('https://t.me/coinoswap/197',page)
    def test_collection_dashboard_and_export_use_verified_post(self):
        result=collect(docs=self.docs,output=self.snapshots/'telegram',now=NOW,fetch=lambda pid:HTML)
        self.assertEqual(result['snapshots_created'],1)
        posts=load_posts(facebook_receipts=self.docs/'daily-rates/facebook-publications',snapshots=self.snapshots)
        self.assertEqual(posts[0]['metrics']['views'],12)
        self.assertIsNone(posts[0]['metrics']['reach'])
        self.assertIsNone(posts[0]['metrics']['comments'])
        page=render(posts=posts,now=NOW)
        self.assertIn('PUBLIC VIEWS',page); self.assertIn('Daily Prices',page)
        self.assertIn('telegram,Daily Prices,daily_rates',csv_report(posts))
    def test_unavailable_embed_does_not_write_false_snapshot(self):
        result=collect(docs=self.docs,output=self.snapshots/'telegram',now=NOW,fetch=lambda pid:'blocked')
        self.assertEqual(result['unavailable_posts'],1)
        self.assertFalse(list(self.snapshots.glob('**/*.json')))
    def test_bad_receipt_cannot_redirect_collector(self):
        self.receipt['public_url']='https://t.me/otherchannel/197'
        (self.folder/'2026-12-05.json').write_text(json.dumps(self.receipt))
        with self.assertRaises(AnalyticsError):load_telegram_receipts(self.docs)

if __name__=='__main__':unittest.main()
