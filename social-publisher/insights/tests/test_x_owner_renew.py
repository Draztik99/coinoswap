import importlib.util,json,unittest
from pathlib import Path
p=Path(__file__).resolve().parents[1]/"private-x"/"renew_private_x.py"
spec=importlib.util.spec_from_file_location("renew_private_x",p)
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
class RenewalTest(unittest.TestCase):
    def test_only_renewal_secrets_updated(self):
        writes=[]
        names=m.REQUIRED|{"EXISTING_OTHER_SECRET"}
        def invoke(command,env,args,**kw):
            if args==["secret","list"]:return names
            self.assertEqual(args,["secret","bulk"])
            writes.append(json.loads(kw["payload"]))
        m.renew("a"*32,"fixture-client-id",command=[],invoke=invoke,parse_names=lambda x:x,authorize=lambda _:{"access_token":"mock-access","refresh_token":"mock-refresh"},read_identity=lambda *a,**kw:{"data":{"id":m.OWNER,"username":"CoinoSwap"}},secret_factory=lambda _: "b"*48)
        self.assertEqual(writes,[{"PRIVATE_X_BOOTSTRAP_REFRESH":"mock-refresh","PRIVATE_X_BOOTSTRAP_ID":"b"*48}])
    def test_wrong_account_no_secret_write(self):
        def invoke(c,e,args,**kw):
            self.assertEqual(args,["secret","list"]);return m.REQUIRED
        with self.assertRaises(ValueError):
            m.renew("a"*32,"fixture-client-id",command=[],invoke=invoke,parse_names=lambda x:x,authorize=lambda _:{"access_token":"mock-access","refresh_token":"mock-refresh"},read_identity=lambda *a,**kw:{"data":{"id":"wrong","username":"wrong"}})
if __name__=="__main__":unittest.main()
