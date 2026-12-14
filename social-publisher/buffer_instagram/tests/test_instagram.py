import importlib.util
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from client import Buffer, Block, CHANNEL_ID, ORGANIZATION_ID
spec = importlib.util.spec_from_file_location('instagram_delivery_under_test', HERE / 'publisher.py')
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)

NOW = datetime.fromisoformat('2026-12-06T14:10:00+02:00')
CHANNEL = dict(id=CHANNEL_ID, organizationId=ORGANIZATION_ID, name='coinoswap', service='instagram',
    type='business', externalLink='https://www.instagram.com/coinoswap/',
    timezone='Africa/Johannesburg', isDisconnected=False, isLocked=False, isQueuePaused=False,
    allowedActions=['scheduleUpdates'])


def png():
    from PIL import Image
    result = BytesIO()
    Image.new('RGB', (1920, 1080), '#101010').save(result, 'PNG')
    return result.getvalue()


class InstagramTests(unittest.TestCase):
    def test_empty_upstream_slot_check_uses_zero_buffer_requests(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(publisher, 'ROOT', Path(temp)), patch.object(publisher, 'Buffer') as api, patch.object(sys, 'argv', ['publisher.py','--upstream-run','42']):
            publisher.main()
            api.assert_not_called()

    def test_target_rejects_personal_disconnected_paused_and_wrong_username(self):
        for changed in ({'type': 'profile'}, {'isDisconnected': True}, {'isQueuePaused': True},
                        {'name': 'anotheraccount'}, {'externalLink': 'https://instagram.com/impostor'}):
            api = Buffer('test-token')
            with patch.object(api, 'graphql', side_effect=[{'account': {'organizations': [{'id':ORGANIZATION_ID}]}},
                    {'channels': [{**CHANNEL, **changed}]}]):
                with self.assertRaises(Block):
                    api.target()

    def test_target_accepts_only_exact_coinoswap_business(self):
        api = Buffer('test-token')
        with patch.object(api, 'graphql', side_effect=[{'account': {'organizations': [{'id':ORGANIZATION_ID}]}}, {'channels':[CHANNEL]}]):
            self.assertEqual(api.target()['id'], CHANNEL['id'])

    def test_partial_pagination_blocks_duplicate_scan(self):
        api = Buffer('test-token')
        page = {'posts': {'edges': [], 'pageInfo': {'hasNextPage': True, 'endCursor': 'next'}}}
        with patch.object(api, 'graphql', return_value=page) as call:
            with self.assertRaises(Block):
                api.posts(CHANNEL)
            self.assertEqual(call.call_count, 3)

    def test_no_http_retry_or_credentials_in_errors(self):
        api = Buffer('secret-do-not-log')
        with patch.object(api.opener, 'open', side_effect=RuntimeError('secret-do-not-log')) as call:
            with self.assertRaises(Block) as caught:
                api.graphql('query { account { id } }')
            self.assertNotIn('secret-do-not-log', str(caught.exception))
            self.assertEqual(call.call_count, 1)

    def test_image_preserves_landscape_design_and_derives_jpeg(self):
        from PIL import Image
        image = Image.open(BytesIO(publisher.jpeg_derivative(png())))
        self.assertEqual(image.format, 'JPEG')
        self.assertEqual(image.size, (1080, 608))

    def test_image_does_not_silently_crop_unsupported_ratio(self):
        from PIL import Image
        data = BytesIO()
        Image.new('RGB', (2000, 500)).save(data, 'PNG')
        with self.assertRaises(Block):
            publisher.jpeg_derivative(data.getvalue())

    def test_private_draft_and_automatic_live_modes_are_distinct(self):
        api = Buffer('test-token')
        with patch.object(api, 'graphql', return_value={'createPost': {'post': {'id':'draft123'}}}) as call:
            api.create(CHANNEL, 'Private draft', 'asset123', draft=True)
            values = call.call_args.args[1]['input']
            self.assertTrue(values['saveToDraft'])
            self.assertEqual(values['mode'], 'addToQueue')
            api.create(CHANNEL, 'Approved content', 'asset123')
            values = call.call_args.args[1]['input']
            self.assertFalse(values['saveToDraft'])
            self.assertEqual(values['mode'], 'shareNow')
            self.assertEqual(values['schedulingType'], 'automatic')

    def test_accepted_is_not_published_and_wrong_permalink_is_blocked(self):
        record = {'caption': 'approved', 'buffer_asset_id': 'asset123'}
        post = dict(channelId=CHANNEL['id'], text='approved', assets=[{'id':'asset123'}],
                    schedulingType='automatic', status='sending')
        publisher.promote(record, post, CHANNEL)
        self.assertEqual(record['status'], 'ACCEPTED')
        self.assertNotIn('public_url', record)
        post.update(status='sent', sentAt='2026-12-06T12:10:01Z', externalLink='https://evil.example/p/123')
        with self.assertRaises(Block):
            publisher.promote(record, post, CHANNEL)
        post['externalLink']='https://www.instagram.com/p/ABC_123/'
        publisher.promote(record, post, CHANNEL)
        self.assertEqual(record['verification'], 'BUFFER_AUTOMATIC_SENT_READBACK')

    def test_wrong_caption_image_and_notification_mode_block_readback(self):
        post = dict(channelId=CHANNEL['id'], text='approved', assets=[{'id':'asset123'}], schedulingType='automatic')
        for changed in ({'text': 'wrong'}, {'assets': [{'id':'wrong'}]}, {'schedulingType':'notification'}, {'channelId':'wrong'}):
            with self.assertRaises(Block):
                publisher.validate_post({**post, **changed}, CHANNEL, caption='approved', asset_id='asset123')

    def test_daily_analysis_uses_spaced_bullets_and_instagram_cta(self):
        context = dict(coins={symbol: {'change_24h': change, 'change_1h': -1, 'change_7d':-10}
            for symbol,change in [('BTC',-2),('ETH',-3),('XMR',-15)]},
            fear_greed={'value':9,'classification':'Extreme Fear'})
        text = publisher.caption_for({}, 'daily-rates', NOW, context=context)
        self.assertIn('Monero in focus', text)
        self.assertIn('\n\n• Short-term trend:', text)
        self.assertIn('Fear & Greed: 9/100', text)
        self.assertIn('Explore CoinoSwap at coinoswap.com.', text)
        self.assertNotIn('link in our bio', text)
        self.assertNotIn('https://', text)
        self.assertNotIn('www.', text)
        self.assertNotIn('utm_source=', text)
        self.assertNotIn('Copy this campaign URL into your browser:', text)
        self.assertNotIn('Market data:', text)

    def test_medium_educational_why_swap_all_assets(self):
        from datetime import timedelta
        from why_swap import QUEUE,coin_key,caption
        from buffer_linkedin.why_swap_caption import EDUCATION,educational_hook,educational_cta
        import re
        for offset in range(60):
            now=NOW+timedelta(days=offset)
            day=now.date()
            for i,(ticker,name,_) in enumerate(QUEUE):
                audit={'coin_key':coin_key(i),'caption':caption(i,day,format_version=7),'cta_text':'old CTA'}
                text=publisher.caption_for(audit,'why-swap',now)
                _,rehook,context,contrast,facts,_=EDUCATION[ticker]
                expected=f"{educational_hook(ticker,day)}\n\n{rehook}\n\nHere's what makes {name} (${ticker}) interesting:\n\n"
                points="\n".join(f"{n}. {fact}." for n,fact in enumerate(facts,1))
                self.assertTrue(text.startswith(expected+points+"\n\n"))
                self.assertNotIn(context,text)
                self.assertNotIn(contrast,text)
                self.assertIn(educational_cta(ticker,name,day,'instagram'),text)
                self.assertIn('Explore CoinoSwap at coinoswap.com.', text)
                self.assertNotIn('link in our bio', text)
                self.assertNotIn('Copy this campaign URL into your browser:', text)
                self.assertNotIn('https://', text)
                self.assertNotIn('www.', text)
                self.assertNotIn('utm_source=', text)
                self.assertEqual(text.count('coinoswap.com'), 1)
                self.assertIn('no-KYC options',text)
                self.assertIn('private swaps where available',text)
                self.assertTrue(('3,100+ trading pairs' in text)!=('No CoinoSwap account registration needed to swap' in text))
                self.assertNotIn('✅',text)
                self.assertLessEqual(len(re.findall(r'(?<!\S)#[A-Za-z0-9_]+',text)),5)
                self.assertLessEqual(len(text.encode('utf-16-le'))//2,2200)
                self.assertTrue(publisher.duplicate([{'text':text,'sentAt':now.isoformat()}],text+' different','why-swap',day.isoformat()))


    def test_weekly_gainers_caption_uses_only_plain_domain(self):
        source = (
            "📈 CoinoSwap Weekly Top Gainers\n\n"
            "Compare swap offers at coinoswap.com\n"
            "👉 https://www.coinoswap.com/?utm_source=instagram&utm_medium=social&utm_campaign=weekly_gainers\n\n"
            "#Crypto #CoinoSwap"
        )
        audit = {'caption': source, 'cta_text': 'Compare swap offers at coinoswap.com'}
        text = publisher.caption_for(audit, 'weekly-gainers', NOW)
        self.assertIn('Explore CoinoSwap at coinoswap.com.', text)
        self.assertNotIn('https://', text)
        self.assertNotIn('www.', text)
        self.assertNotIn('utm_', text)
        self.assertNotIn('Copy this campaign', text)

    def test_instagram_caption_guard_allows_only_bare_domain_or_bio_reference(self):
        for valid in ('Explore CoinoSwap at coinoswap.com.', 'Explore CoinoSwap via the link in our bio.'):
            self.assertEqual(publisher.validate_instagram_caption_links(valid), valid)
        for invalid in (
            'https://www.coinoswap.com/?utm_source=instagram',
            'www.coinoswap.com',
            'coinoswap.com/?utm_source=instagram',
            'example.com',
            'Copy this campaign URL into your browser',
        ):
            with self.assertRaises(Block):
                publisher.validate_instagram_caption_links(invalid)

    def test_exact_or_same_day_series_duplicate_is_blocked(self):
        posts = [{'text':'Monero in focus 📊\nDifferent market figures', 'sentAt': NOW.isoformat()}]
        self.assertTrue(publisher.duplicate(posts, 'new caption', 'daily-rates', '2026-12-06'))
        self.assertFalse(publisher.duplicate(posts, 'new caption', 'weekly-gainers', '2026-12-06'))

    def test_unknown_create_outcome_retains_one_reservation_no_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            api=unittest.mock.Mock()
            api.posts.return_value=[]
            api.upload.return_value='asset123'
            api.create.side_effect=Block('unknown outcome')
            receipt={'date_sast':'2026-12-06','source_commit':'a'*40,'source_image_sha256':'b'*64,'github_run_id':'42'}
            audit={'caption':'Weekly Top Gainers\nCompare swap offers at coinoswap.com'}
            remote=unittest.mock.Mock(returncode=2)
            with patch.object(publisher.subprocess, 'run', return_value=remote), patch.object(publisher.TagReservation, '_reserve_tag') as reserve, patch.object(publisher, 'datetime', wraps=datetime) as clock:
                clock.now.return_value=NOW
                with self.assertRaises(Block):
                    publisher.publish(Path(directory), api, CHANNEL, 'weekly-gainers', receipt, (audit,png(),''), NOW)
                self.assertEqual(reserve.call_count, 1)
                self.assertEqual(api.create.call_count, 1)

    def test_existing_reservation_skips_every_buffer_write(self):
        with tempfile.TemporaryDirectory() as directory:
            api=unittest.mock.Mock()
            with patch.object(publisher.subprocess, 'run', return_value=unittest.mock.Mock(returncode=0)):
                publisher.publish(Path(directory), api, CHANNEL, 'weekly-gainers', {'date_sast':'2026-12-06'}, ({},b'', ''), NOW)
            api.upload.assert_not_called()
            api.create.assert_not_called()


if __name__ == '__main__':
    unittest.main()
