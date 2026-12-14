import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch, MagicMock
from datetime import datetime, timedelta
from io import BytesIO
from urllib.error import HTTPError, URLError

spec = importlib.util.spec_from_file_location('telegram_publisher', Path(__file__).resolve().parents[1] / 'publisher.py')
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)

class TelegramSafety(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 6, 12, 0, tzinfo=p.SAST)
        self.image = b'\x89PNG\r\n\x1a\nfixture'
        self.digest = hashlib.sha256(self.image).hexdigest()
        self.receipt = dict(status='PUBLISHED', verification='META_PAGE_PHOTO_READBACK',
            github_run_id='123', date_sast='2026-12-06', published_at_sast=self.now.isoformat(),
            source_commit='a' * 40, source_image_sha256=self.digest)
        self.audit = dict(status='VALIDATED', date_sast='2026-12-06', image={'sha256': self.digest}, caption='Compare BTC < ETH & XMR',
            coins={coin: {'coinmarketcap': {'updated_sast': (self.now - timedelta(minutes=2)).isoformat()}} for coin in ('BTC','ETH','XMR')})
    def load(self, series='daily-rates'):
        with patch.object(p.subprocess, 'check_output', side_effect=[json.dumps(self.audit).encode(), self.image]):
            return p.source_for(Path('/unused'), series, self.receipt, self.now, '123')
    def test_footer_links_and_html_escape(self):
        text = p.make_caption('Swap <BTC> & ETH')
        self.assertIn('&lt;BTC&gt; &amp; ETH', text)
        for _, url in p.FOOTER_LINKS:
            self.assertEqual(text.count('href="' + url + '"'), 1)
    def test_hashtag_campaign_policy(self):
        import re
        for ticker in p.ASSET_TOPICS:
            tags = p.telegram_hashtags('why-swap', ticker=ticker).split()
            self.assertEqual(tags, ['#'+ticker])
            self.assertIn('#'+ticker, tags)
            competing = {'#'+t for t in p.ASSET_TOPICS if t != ticker}
            self.assertFalse(competing.intersection(tags))
        caption = p.make_caption('Why swap XLM?\n\n#ETH #BTC #XLM', series='why-swap', ticker='XLM')
        self.assertNotIn('#ETH', caption)
        self.assertNotIn('#BTC', caption)
        self.assertEqual(len(re.findall(r'#[A-Za-z0-9_]+', caption)), 1)
        weekly = p.telegram_hashtags('weekly-gainers', ranked_assets=('XLM','ETH','BTC','SOL','KAS','XMR'))
        self.assertEqual(weekly, '#XLM #ETH #BTC #SOL #KAS')
        daily = p.telegram_hashtags('daily-rates')
        self.assertEqual(daily, '#CryptoMarket')
        self.assertFalse({'#BTC','#ETH','#XMR'}.intersection(daily.split()))

    def test_native_clickable_campaign_labels_preserve_target(self):
        import html
        from campaign_urls import campaign_url, direct_campaign_url
        for series,ticker in [('why-swap','XLM'),('daily-rates',None),('weekly-gainers',None)]:
            for url in (campaign_url('telegram',series,self.now.date(),ticker),
                        direct_campaign_url('telegram',series,self.now.date(),ticker)):
                text=p.make_caption('Test campaign\n\n'+url,series=series,ticker=ticker,day=self.now.date())
                label='Swap for XLM' if ticker else 'https://coinoswap.com'
                self.assertIn('<a href="'+html.escape(url,quote=True)+'">'+label+'</a>',text)
                self.assertEqual(text.count('href="'+html.escape(url,quote=True)+'"'),2)
                self.assertNotIn('\n\n\n',text)
                self.assertIn('https://x.com/CoinoSwap',text)
                self.assertIn('https://www.youtube.com/@coinoswap',text)

    def test_telegram_http_error_is_useful_and_never_exposes_token(self):
        token = '123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk'
        api = p.Telegram(token)
        api.opener = MagicMock()
        body = json.dumps({'ok': False, 'error_code': 400,
                           'description': 'Bad Request: caption is too long'}).encode()
        api.opener.open.side_effect = HTTPError(
            api.base + 'sendPhoto', 400, 'Bad Request', {}, BytesIO(body)
        )
        with self.assertRaises(p.Block) as caught:
            api.call('sendPhoto', {'chat_id': -100}, image=self.image)
        message = str(caught.exception)
        self.assertIn('Telegram HTTP 400', message)
        self.assertIn('caption is too long', message)
        self.assertNotIn(token, message)

    def test_telegram_transport_error_reports_safe_reason(self):
        api = p.Telegram('123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijk')
        api.opener = MagicMock()
        api.opener.open.side_effect = URLError('Temporary failure in name resolution')
        with self.assertRaises(p.Block) as caught:
            api.call('getMe', {})
        self.assertIn('transport error', str(caught.exception))
        self.assertIn('Temporary failure in name resolution', str(caught.exception))
        self.assertNotIn('123456:', str(caught.exception))

    def test_caption_limit_fails_without_truncation(self):
        with self.assertRaises(p.Block): p.make_caption('a' * 1024)
    def test_same_day_source_verified_by_both_checksums(self):
        self.assertEqual(self.load()[1], self.image)
        self.receipt['source_image_sha256'] = '0' * 64
        with self.assertRaises(p.Block): self.load()
    def test_old_receipt_is_not_replayed(self):
        self.receipt['published_at_sast'] = (self.now - timedelta(minutes=11)).isoformat()
        self.assertIsNone(self.load())
    def test_wrong_run_is_not_replayed(self):
        self.receipt['github_run_id'] = '456'
        self.assertIsNone(self.load())
    def test_stale_prices_block_send(self):
        self.audit['coins']['XMR']['coinmarketcap']['updated_sast'] = (self.now - timedelta(minutes=6)).isoformat()
        with self.assertRaises(p.Block): self.load()
    def test_unverified_receipt_blocks_send(self):
        self.receipt['status'] = 'UNKNOWN'
        with self.assertRaises(p.Block): self.load()
    def test_weekly_uses_flat_image_checksum(self):
        self.audit['image_sha256'] = self.audit.pop('image')['sha256']
        self.assertIsNotNone(self.load('weekly-gainers'))
    def test_why_swap_uses_exact_coin_source(self):
        self.receipt['coin_key'] = '04-ZEC'
        self.assertIsNotNone(self.load('why-swap'))
        self.receipt['coin_key'] = '../escape'
        with self.assertRaises(p.Block): self.load('why-swap')
    def test_wrong_channel_or_missing_post_permission(self):
        api = MagicMock()
        api.call.side_effect = [{'is_bot': True, 'id': 7, 'username': 'coinoswapsocialbot'},
            {'id': -100, 'title': 'Wrong channel', 'type': 'channel'}]
        with self.assertRaises(p.Block): p.preflight(api, '@channel')
        api.call.side_effect = [{'is_bot': True, 'id': 7, 'username': 'coinoswapsocialbot'},
            {'id': -100, 'title': 'CoinoSwap | Exchange News', 'type': 'channel'},
            {'status': 'administrator', 'can_post_messages': False}]
        with self.assertRaises(p.Block): p.preflight(api, '@channel')
    def test_reservation_precedes_only_send_and_unknown_has_no_retry(self):
        order = []
        api = MagicMock()
        def send(*args, **kwargs):
            order.append('send')
            raise p.Block('unknown')
        api.call.side_effect = send
        with tempfile.TemporaryDirectory() as d, patch.object(p.subprocess, 'run', return_value=MagicMock(returncode=2)), patch.object(p.TagReservation, '_reserve_tag', side_effect=lambda *a, **k: order.append('reserve')):
            with self.assertRaises(p.Block):
                p.publish(Path(d), api, {'id': -100}, 'daily-rates', self.receipt, self.load(), self.now)
        self.assertEqual(order, ['reserve', 'send'])
        self.assertEqual(api.call.call_count, 1)
    def test_existing_remote_reservation_does_not_send(self):
        api = MagicMock()
        with tempfile.TemporaryDirectory() as d, patch.object(p.subprocess, 'run', return_value=MagicMock(returncode=0)):
            p.publish(Path(d), api, {'id': -100}, 'daily-rates', self.receipt, self.load(), self.now)
        api.call.assert_not_called()

    def test_reserved_recovery_creates_second_lock_before_single_send(self):
        api = MagicMock()
        api.call.return_value = {'chat': {'id': -100}, 'message_id': 214, 'photo': [{'file_id': 'x'}],
                                 'date': int(self.now.timestamp())}
        reserved = []
        with tempfile.TemporaryDirectory() as d, \
             patch.object(p.subprocess, 'run', side_effect=[MagicMock(returncode=0), MagicMock(returncode=2)]), \
             patch.object(p.TagReservation, '_reserve_tag', side_effect=lambda tag, request_id=None: reserved.append(tag)):
            receipt = dict(self.receipt, mode='INDEPENDENT_TELEGRAM', source_audit_path='docs/source.json')
            p.publish(Path(d), api, {'id': -100, 'username': 'coinoswap'}, 'daily-rates',
                      receipt, (self.audit, self.image, 'caption'), self.now, existing_reservation=True)
            self.assertEqual(reserved, ['coinoswap-telegram-daily-rates-2026-12-06-recovery-1'])
            self.assertEqual(api.call.call_count, 1)
            saved = json.loads((Path(d) / 'docs/daily-rates/telegram-publications/2026-12-06.json').read_text())
            self.assertEqual(saved['reservation_tag'], reserved[0])

    def test_reserved_recovery_never_sends_twice(self):
        api = MagicMock()
        with tempfile.TemporaryDirectory() as d, \
             patch.object(p.subprocess, 'run', side_effect=[MagicMock(returncode=0), MagicMock(returncode=0)]):
            receipt = dict(self.receipt, mode='INDEPENDENT_TELEGRAM', source_audit_path='docs/source.json')
            with self.assertRaises(p.Block):
                p.publish(Path(d), api, {'id': -100}, 'daily-rates', receipt,
                          (self.audit, self.image, 'caption'), self.now, existing_reservation=True)
        api.call.assert_not_called()

if __name__ == '__main__': unittest.main()
