import io
import unittest
from unittest.mock import Mock
import requests
from datetime import datetime
from PIL import Image
from weekly_gainers import Block, SAST, caption, render, select_coins, target_for, scheduled_window, ranked_snapshot, provider_logo


class WeeklyGainersTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 11, 14, 56, tzinfo=SAST)
        self.payload = {'status': {'error_code': '0'}, 'data': [
            {'id': i, 'cmc_rank': i, 'name': 'Coin '+str(i), 'symbol': 'C'+str(i),
             'quote': {'USD': {'last_updated': self.now.isoformat(), 'percent_change_7d': i/10}}}
            for i in range(1, 301)]}

    def test_friday_recovery_window_and_no_monday_or_saturday_replay(self):
        self.assertTrue(scheduled_window(self.now,preparation=True))
        self.assertFalse(scheduled_window(self.now))
        self.assertTrue(scheduled_window(self.now.replace(hour=15,minute=0)))
        self.assertTrue(scheduled_window(self.now.replace(hour=16,minute=40)))
        self.assertTrue(scheduled_window(self.now.replace(hour=17,minute=0)))
        self.assertTrue(scheduled_window(self.now.replace(hour=19,minute=50)))
        self.assertFalse(scheduled_window(self.now.replace(hour=19,minute=51)))
        self.assertFalse(scheduled_window(self.now.replace(day=7,hour=15)))
        self.assertFalse(scheduled_window(self.now.replace(day=12,hour=15)))

    def test_sorts_seven_day_change_only_within_top_300(self):
        self.payload['data'].append({'id': 301, 'cmc_rank': 301})
        coins = select_coins(self.payload, self.now)
        self.assertEqual([c['id'] for c in coins], [300, 299, 298, 297, 296])
        self.assertIn('Coin 300 $C300 +30.0%', caption(coins))
        self.assertNotIn('top 300', caption(coins))

    def test_incomplete_or_duplicate_ranks_block(self):
        self.payload['data'].pop()
        with self.assertRaises(Block):
            select_coins(self.payload, self.now)

    def test_stale_snapshot_blocks(self):
        self.payload['data'][-1]['quote']['USD']['last_updated'] = '2026-12-10T10:00:00+02:00'
        with self.assertRaises(Block):
            select_coins(self.payload, self.now)

    def test_unicode_symbols_are_valid_market_records(self):
        self.payload['data'][-1]['symbol'] = '币安人生'
        coins = select_coins(self.payload, self.now)
        self.assertEqual(coins[0]['symbol'], '币安人生')

    def market_rows(self, low, high):
        return [dict(id='coin-'+str(i), market_cap_rank=i, name='Coin '+str(i),
                     symbol='c'+str(i), image='https://coin-images.coingecko.com/test.png',
                     last_updated=self.now.isoformat(), price_change_percentage_7d_in_currency=i/10)
                for i in range(low, high+1)]

    def response(self, rows):
        response = Mock()
        response.json.return_value = rows
        return response

    def test_overlapping_page_and_boundary_drift_keep_exact_top_300(self):
        page1 = self.market_rows(1,250)
        # A shifted second page still contains every rank 251–300.
        page2 = self.market_rows(199,398)
        page2.append(dict(page2[1]))  # Exact repeat within the ignored overlap.
        get = Mock(side_effect=[self.response(page1),self.response(page2)])
        coins = ranked_snapshot(get=get, now=lambda:self.now, wait=Mock())
        self.assertEqual([c['market_cap_rank'] for c in coins],[300,299,298,297,296])
        self.assertEqual([c.kwargs['params']['per_page'] for c in get.call_args_list],[250,200])

    def test_exact_duplicate_rank_and_id_is_deduplicated(self):
        page1 = self.market_rows(1,250)
        page1.append(dict(page1[10]))
        get = Mock(side_effect=[self.response(page1),self.response(self.market_rows(201,400))])
        self.assertEqual(len(ranked_snapshot(get=get,now=lambda:self.now,wait=Mock())),5)

    def test_conflicting_rank_or_missing_rank_refetches_both_pages(self):
        p1 = self.market_rows(1,250)
        p2 = self.market_rows(201,400)
        conflict = dict(p2[50],id='coin-1')
        bad = p2[:50]+[conflict]+p2[51:]
        gap = [r for r in p2 if r['market_cap_rank']!=290]
        get = Mock(side_effect=[self.response(p1),self.response(bad),
                                self.response(p1),self.response(gap),
                                self.response(p1),self.response(p2)])
        wait = Mock()
        self.assertEqual(len(ranked_snapshot(get=get,now=lambda:self.now,wait=wait)),5)
        self.assertEqual(get.call_count,6)
        self.assertEqual(wait.call_count,2)

    def test_persistent_rank_conflict_blocks_after_bounded_attempts(self):
        p1 = self.market_rows(1,250)
        p1.append(dict(p1[0],id='different-asset'))
        get = Mock(side_effect=[self.response(p1),self.response(self.market_rows(201,400))]*3)
        with self.assertRaises(Block):
            ranked_snapshot(get=get,now=lambda:self.now,wait=Mock())
        self.assertEqual(get.call_count,6)

    def test_transient_network_error_retries_entire_market_read(self):
        get = Mock(side_effect=[requests.Timeout(),self.response(self.market_rows(1,250)),
                               self.response(self.market_rows(201,400))])
        self.assertEqual(len(ranked_snapshot(get=get,now=lambda:self.now,wait=Mock())),5)
        self.assertEqual(get.call_count,3)

    def test_rate_limit_respects_provider_retry_after(self):
        response = requests.Response()
        response.status_code = 429
        response.headers['Retry-After'] = '24'
        get = Mock(side_effect=[response,self.response(self.market_rows(1,250)),
                               self.response(self.market_rows(201,400))])
        wait = Mock()
        self.assertEqual(len(ranked_snapshot(get=get,now=lambda:self.now,wait=wait)),5)
        wait.assert_called_once_with(24)

    def test_long_rate_limit_defers_without_hammering(self):
        response = requests.Response()
        response.status_code = 429
        response.headers['Retry-After'] = '120'
        get = Mock(return_value=response)
        with self.assertRaisesRegex(Block,'defer'):
            ranked_snapshot(get=get,now=lambda:self.now,wait=Mock())
        self.assertEqual(get.call_count,1)

    def test_logo_transient_failure_retries_without_inventing_logo(self):
        image = io.BytesIO()
        Image.new('RGBA',(64,64),'#ffa400').save(image,'PNG')
        good = Mock(content=image.getvalue())
        get = Mock(side_effect=[requests.Timeout(),good])
        coin = {'logo_url':'https://coin-images.coingecko.com/test.png'}
        self.assertEqual(provider_logo(coin,get=get,wait=Mock()).size,(64,64))
        self.assertEqual(get.call_count,2)

    def test_long_names_render_to_standard_social_size(self):
        coins = select_coins(self.payload, self.now)
        coins[0]['name'] = 'Quantum Resistant Ledger'
        logos = {c['id']: Image.new('RGBA', (128,128), '#ffa400') for c in coins}
        with Image.open(io.BytesIO(render(coins, self.now, logos))) as image:
            self.assertEqual(image.size, (1920,1080))
        self.assertEqual(target_for(self.now).hour, 15)


if __name__ == '__main__':
    unittest.main()
