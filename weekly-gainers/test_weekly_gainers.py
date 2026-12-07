import io
import unittest
from datetime import datetime
from PIL import Image
from weekly_gainers import Block, SAST, caption, render, select_coins, target_for, scheduled_window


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
        self.assertFalse(scheduled_window(self.now.replace(hour=17,minute=1)))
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

    def test_long_names_render_to_standard_social_size(self):
        coins = select_coins(self.payload, self.now)
        coins[0]['name'] = 'Quantum Resistant Ledger'
        logos = {c['id']: Image.new('RGBA', (128,128), '#ffa400') for c in coins}
        with Image.open(io.BytesIO(render(coins, self.now, logos))) as image:
            self.assertEqual(image.size, (1920,1080))
        self.assertEqual(target_for(self.now).hour, 15)


if __name__ == '__main__':
    unittest.main()
