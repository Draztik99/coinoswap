import sys,unittest
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from instagram_direct_probe import probe
class InstagramProbeTests(unittest.TestCase):
    def test_missing_token_no_request(self):
        reader=Mock()
        self.assertEqual(probe('',reader=reader),{'status':'not_configured'})
        reader.assert_not_called()
    def test_wrong_account_stops(self):
        reader=Mock(return_value={'username':'other'})
        with self.assertRaises(ValueError):probe('fake',reader=reader)
        self.assertEqual(reader.call_count,1)
    def test_matched_receipt_only_and_zero_valid(self):
        def reader(path,params,token):
            if path=='me':return {'username':'CoinoSwap','followers_count':123,'media_count':7}
            if path=='me/media':return {'data':[{'id':'987','permalink':'https://www.instagram.com/p/wrong/','media_type':'IMAGE'},{'id':'123','permalink':'https://www.instagram.com/p/right/','media_type':'IMAGE','like_count':0}]}
            self.assertEqual(path,'123/insights')
            return {'data':[{'name':params['metric'],'values':[{'value':0}]}]}
        with patch('instagram_direct_probe.verified_receipts',return_value=[{'public_url':'https://www.instagram.com/p/right/'}]):
            r=probe('fake',reader=reader)
        self.assertEqual(r['status'],'insights_verified')
        self.assertEqual(len(r['available']),5)
        self.assertNotIn('123',str(r))
if __name__=='__main__':unittest.main()
