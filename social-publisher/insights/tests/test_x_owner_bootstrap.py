import importlib.util, json, sys, unittest
from pathlib import Path
from types import SimpleNamespace
p=Path(__file__).resolve().parents[1]/"private-x"/"bootstrap.py"
spec=importlib.util.spec_from_file_location("private_x_bootstrap",p)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class BootstrapTests(unittest.TestCase):
    def test_values_only_in_stdin_and_no_overwrite(self):
        calls=[]
        def run(argv,**kw):
            calls.append((argv,kw))
            if len(calls)==1:return SimpleNamespace(returncode=0,stdout="[]")
            if len(calls)==2:return SimpleNamespace(returncode=0,stdout="")
            return SimpleNamespace(returncode=0,stdout=json.dumps([{"name":s} for s in m.SECRET_NAMES]))
        m.provision("a"*32,"fake-client-id",command=["wrangler"],runner=run,
                    authorizer=lambda c:{"refresh_token":"synthetic-secret"})
        self.assertEqual(len(calls),3)
        self.assertNotIn("synthetic-secret"," ".join(calls[1][0]))
        self.assertEqual(json.loads(calls[1][1]["input"])["PRIVATE_X_BOOTSTRAP_REFRESH"],"synthetic-secret")
        self.assertEqual(calls[1][1]["env"]["CLOUDFLARE_ACCOUNT_ID"],"a"*32)
        self.assertIsNone(calls[0][1]["input"])
        self.assertIsNone(calls[2][1]["input"])
    def test_refuses_existing_secret_before_authorizing(self):
        def run(*args,**kwargs):return SimpleNamespace(returncode=0,stdout='[{"name":"PRIVATE_X_ENCRYPTION_KEY"}]')
        def authorize(*args):self.fail("must not authorize over existing key")
        with self.assertRaises(ValueError):
            m.provision("a"*32,"fake-client-id",command=["wrangler"],runner=run,authorizer=authorize)
    def test_cli_failure_before_authorization(self):
        def run(*args,**kwargs):return SimpleNamespace(returncode=1,stdout="sensitive response")
        with self.assertRaisesRegex(RuntimeError,"no diagnostic output"):
            m.provision("a"*32,"fake-client-id",command=["wrangler"],runner=run)
if __name__=="__main__":unittest.main()
