import json,sys,tempfile,unittest
from pathlib import Path
from email.message import Message
from datetime import datetime
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from budgeted_buffer import BudgetedBuffer,limits,targets,LIMIT
import buffer_channel_summary as summary
from client import Buffer,Block,CHANNEL_ID,ORGANIZATION_ID
import linkedin_buffer
PAYLOAD=b'{"query":"query { account { id } }"}'
NOW=datetime.fromisoformat('2026-12-07T21:00:00+02:00')
def headers(month=2500,day=500,short=120):
    h=Message()
    for q,w,r,n in [(150,900,short,'15min'),(600,86400,day,'1day'),(3000,2592000,month,'30days')]:
        h.add_header('RateLimit-Policy',f'"{q}-in-{n}"; q={q}; w={w}; pk=:private:')
        h.add_header('RateLimit',f'"{q}-in-{n}"; r={r}; t={w-1}')
    return h
class BudgetTests(unittest.TestCase):
    def test_limit_and_mutation(self):
        api=BudgetedBuffer('fake',limit=18)
        with patch.object(Buffer,'request',return_value={}) as call:
            for i in range(6):api.request('https://api.buffer.com',PAYLOAD)
            api.allocate(6)
            with self.assertRaises(Block):api.request('https://api.buffer.com',PAYLOAD)
            with self.assertRaises(Block):api.request('https://api.buffer.com',b'{"query":"mutation { createPost }"}')
            self.assertEqual(call.call_count,6)
    def test_channel_allocation_leaves_other_requests(self):
        api=BudgetedBuffer('fake')
        with patch.object(Buffer,'request',return_value={}) as call:
            for cap in (1,2,2,1):
                api.allocate(cap)
                for i in range(cap):api.request('https://api.buffer.com',PAYLOAD)
                with self.assertRaises(Block):api.request('https://api.buffer.com',PAYLOAD)
            self.assertEqual(call.call_count,LIMIT)
    def test_stop_after_rate_limit(self):
        api=BudgetedBuffer('fake')
        with patch.object(Buffer,'request',side_effect=Block('Buffer HTTP 429')) as call:
            for _ in range(2):
                with self.assertRaises(Block):api.request('https://api.buffer.com',PAYLOAD)
            self.assertEqual(call.call_count,1)
    def test_actual_provider_quota_and_reserve(self):
        w=limits(headers());self.assertEqual(w['2592000']['remaining'],2500)
        self.assertNotIn('private',str(w))
        api=BudgetedBuffer('fake');api._observe_rate_limits(headers(month=1200))
        self.assertTrue(api.blocked);self.assertEqual(api.stop_reason,'publishing_reserve')
        with patch.object(Buffer,'request') as call:
            with self.assertRaises(Block):api.request('https://api.buffer.com',PAYLOAD)
            call.assert_not_called()
    def test_missing_headers_block_further_reads(self):
        api=BudgetedBuffer('fake');api._observe_rate_limits(Message())
        self.assertTrue(api.blocked);self.assertEqual(api.stop_reason,'quota_headers_unavailable')
    def test_shared_discovery_is_one_query_and_checks_identity(self):
        api=Mock();ig=dict(id=CHANNEL_ID,organizationId=ORGANIZATION_ID,name='coinoswap',service='instagram',type='business',externalLink='https://www.instagram.com/coinoswap',isDisconnected=False,isLocked=False,isQueuePaused=False,allowedActions=['scheduleUpdates','viewInsights'])
        li=dict(id=linkedin_buffer.CHANNEL_ID,organizationId=ORGANIZATION_ID,service='linkedin',type='page',externalLink=linkedin_buffer.PAGE,isDisconnected=False,allowedActions=['viewInsights'])
        api.graphql.return_value=dict(account={'organizations':[{'id':ORGANIZATION_ID}]},channels=[ig,li])
        self.assertEqual(set(targets(api)),{'instagram','linkedin'});self.assertEqual(api.graphql.call_count,1)
        ig['id']='wrong';self.assertEqual(set(targets(api)),{'linkedin'})
    def test_combined_summaries_one_call(self):
        api=Mock();payload={'metricsUpdatedAt':NOW.isoformat(),'metrics':[{'type':'postCount','value':3,'unit':'count'}]}
        api.graphql.return_value={'instagram':payload,'linkedin':payload}
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(set(summary.save_combined(api,NOW,Path(tmp))),{'instagram','linkedin'})
            self.assertEqual(api.graphql.call_count,1)
            self.assertEqual(api.graphql.call_args.args[1]['ig']['channelIds'],[CHANNEL_ID])
if __name__=='__main__':unittest.main()
