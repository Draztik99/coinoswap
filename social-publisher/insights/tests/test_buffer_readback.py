import sys,unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
# Import established client path configuration before shared helper.
import instagram_buffer
from client import Block
from buffer_readback import prioritize,read_post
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
if __name__=='__main__':unittest.main()
