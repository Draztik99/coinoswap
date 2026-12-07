import sys, unittest
from pathlib import Path
from datetime import datetime, timezone
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from x_owner_grant import OFFLINE_SCOPE, validate_grant, renew_grant, renewal_due

NOW = datetime(2026,12,7,12,tzinfo=timezone.utc)
def payload(**changes):
    return dict(dict(access_token="synthetic-access", refresh_token="synthetic-refresh",
                     scope=OFFLINE_SCOPE, token_type="bearer", expires_in=7200), **changes)

class OfflineGrantTests(unittest.TestCase):
    def test_lifetime(self):
        grant=validate_grant(payload(), NOW)
        self.assertFalse(renewal_due(grant, NOW))
        self.assertTrue(renewal_due(grant, NOW.replace(hour=13,minute=55)))
    def test_reject_write_permission(self):
        with self.assertRaises(ValueError):
            validate_grant(payload(scope=OFFLINE_SCOPE+" tweet.write"), NOW)
    def test_reject_missing_refresh_token(self):
        with self.assertRaises(ValueError):
            validate_grant(payload(refresh_token=None), NOW)
    def test_rotation_and_single_request(self):
        calls=[]
        def reader(url, **kwargs):
            calls.append((url, kwargs))
            return payload(refresh_token="rotated-synthetic")
        old=validate_grant(payload(), NOW)
        new=renew_grant("synthetic-client",old,reader=reader,clock=lambda:NOW)
        self.assertEqual(len(calls),1)
        self.assertEqual(calls[0][1]["data"]["refresh_token"],"synthetic-refresh")
        self.assertEqual(new["refresh_token"],"rotated-synthetic")
        self.assertEqual(old["refresh_token"],"synthetic-refresh")
    def test_missing_scope_on_refresh_inherits_prior_grant(self):
        def reader(*args,**kwargs):
            result=payload()
            del result["scope"]
            return result
        old=validate_grant(payload(),NOW)
        self.assertEqual(renew_grant("synthetic-client",old,reader=reader,clock=lambda:NOW)["scope"],OFFLINE_SCOPE)
    def test_failure_no_retry(self):
        calls=[]
        def reader(*args,**kwargs):
            calls.append(1)
            raise RuntimeError("synthetic failure")
        with self.assertRaises(RuntimeError):
            renew_grant("synthetic-client",validate_grant(payload(),NOW),reader=reader)
        self.assertEqual(len(calls),1)
if __name__=="__main__":unittest.main()
