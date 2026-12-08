import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# Import established client path configuration before shared helper.
import instagram_buffer
from client import Block
from buffer_readback import prioritize,read_post,exact_posts
NOW=datetime.fromisoformat('2026-12-07T17:00:00+02:00')
def row(pid,status='PUBLISHED',days=0):
    at=NOW-timedelta(days=days)
    return dict(buffer_post_id=pid,status=status,date_sast=at.date().isoformat(),published_at_sast=at.isoformat())
class BufferReadbackTests(unittest.TestCase):
    def test_required_missing_identity_prioritized(self):
        records=[('old',row('old',days=2)),('recent',row('recent')),('missing',row('missing',days=3)),('accepted',row('accepted','ACCEPTED'))]
        self.assertEqual([k for k,_ in prioritize(records,{'old':{},'recent':{},'accepted':{}})],['missing','accepted','recent','old'])
    def test_optional_refusal_preserves_batch(self):
        api=Mock();api.post.side_effect=Block('Analytics budget exhausted')
        batch={'id':'a','metrics':[{'unit':'count','value':0}]}
        self.assertEqual(read_post(api,row('a'),batch,NOW,grace_hours=24),(batch,True))
    def test_required_refusal_remains_failure(self):
        api=Mock();api.post.side_effect=Block('Analytics budget exhausted')
        with self.assertRaises(Block):
            read_post(api,row('a'),None,NOW,grace_hours=24)
    def test_positive_measurement_does_not_use_extra_request(self):
        api=Mock();batch={'id':'a','metrics':[{'unit':'count','value':4}]}
        self.assertEqual(read_post(api,row('a'),batch,NOW,grace_hours=24),(batch,False))
        api.post.assert_not_called()
    def test_successful_retry_keeps_exact_response(self):
        api=Mock();api.post.return_value={'id':'a','metrics':[{'unit':'count','value':2}]}
        self.assertEqual(read_post(api,row('a'),{'id':'a'},NOW,grace_hours=24),(api.post.return_value,False))
    def test_exact_ids_use_one_query_not_individual_lookups(self):
        api=Mock()
        api.graphql.side_effect=lambda q,v:{k:{'id':x['id'],'metrics':[]} for k,x in v.items()}
        records=[('a',row('post001')),('b',row('post002','ACCEPTED')),('c',row('post003',days=31))]
        result,failed,deferred=exact_posts(api,records,NOW)
        self.assertEqual(set(result),{'post001','post002'})
        self.assertEqual((failed,deferred),(0,0))
        self.assertEqual(api.graphql.call_count,1)
        self.assertEqual(api.graphql.call_args.args[1]['p0'],{'id':'post002'})
        api.post.assert_not_called()
    def test_exact_batch_mismatch_and_capacity(self):
        api=Mock()
        api.graphql.return_value={'p0':{'id':'wrong'}}
        result,failed,deferred=exact_posts(api,[('a',row('post001','ACCEPTED')),('b',row('post002'))],NOW,max_batches=1,batch_size=1)
        self.assertEqual(result,{})
        self.assertEqual((failed,deferred),(1,1))
    def test_exact_batch_failure_retains_other_successful_batch(self):
        api=Mock()
        api.graphql.side_effect=[Block('unavailable'),{'p0':{'id':'post002'}}]
        result,failed,deferred=exact_posts(api,[('a',row('post001')),('b',row('post002'))],NOW,batch_size=1)
        self.assertEqual(set(result),{'post002'})
        self.assertEqual((failed,deferred),(1,0))
    def test_recent_posts_always_selected_before_rotating_history(self):
        api=Mock()
        api.graphql.side_effect=lambda q,v:{k:{'id':x['id'],'metrics':[]} for k,x in v.items()}
        records=[('new',row('new001')),('new2',row('new002',days=1))]+[(str(i),row('old%03d'%i,days=3+i%20)) for i in range(30)]
        for n in range(6):
            result,failed,deferred=exact_posts(api,records,NOW+timedelta(minutes=5*n),max_batches=1,batch_size=3)
            self.assertIn('new001',result)
            self.assertIn('new002',result)
            self.assertEqual(len(result),3)
        self.assertEqual(api.graphql.call_count,6)
        api.post.assert_not_called()
if __name__=='__main__':unittest.main()
