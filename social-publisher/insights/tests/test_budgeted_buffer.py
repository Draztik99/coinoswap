import json,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from budgeted_buffer import BudgetedBuffer
from client import Buffer,Block
class BudgetTests(unittest.TestCase):
    def test_limit_and_mutation(self):
        api=BudgetedBuffer('fake',limit=18)
        payload=json.dumps({'query':'query { account { id } }'}).encode()
        with patch.object(Buffer,'request',return_value={}) as call:
            for i in range(6):api.request('https://api.buffer.com',payload)
            with self.assertRaises(Block):api.request('https://api.buffer.com',payload)
            api.channel_start=api.used
            api.request('https://api.buffer.com',payload)
            with self.assertRaises(Block):api.request('https://api.buffer.com',b'{"query":"mutation { createPost }"}')
            self.assertEqual(call.call_count,7)
    def test_reallocated_channel_allowances_stay_within_global_cap(self):
        api=BudgetedBuffer('fake',limit=18)
        payload=b'{"query":"query { account { id } }"}'
        with patch.object(Buffer,'request',return_value={}) as call:
            for cap in (7,7,4):
                api.channel_start=api.used
                api.channel_limit=cap
                for i in range(cap):api.request('https://api.buffer.com',payload)
                with self.assertRaises(Block):api.request('https://api.buffer.com',payload)
            self.assertEqual(call.call_count,18)
    def test_stop_after_rate_limit(self):
        api=BudgetedBuffer('fake')
        payload=b'{"query":"query { account { id } }"}'
        with patch.object(Buffer,'request',side_effect=Block('Buffer HTTP 429')) as call:
            with self.assertRaises(Block):api.request('https://api.buffer.com',payload)
            with self.assertRaises(Block):api.request('https://api.buffer.com',payload)
            self.assertEqual(call.call_count,1)
if __name__=='__main__':unittest.main()
