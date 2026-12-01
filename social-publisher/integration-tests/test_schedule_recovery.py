import json
import sys
import unittest
import tempfile
from dataclasses import replace
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"social-publisher"),str(ROOT/"social-publisher/live"),str(ROOT/"daily-rates"),str(ROOT/"social-publisher/live/tests")]
from test_facebook_once import asset, FakeMeta, NOW, ENV, SECRET, COMMIT
from facebook_once import publish_once, APPROVAL_PHRASE
from why_swap_reconcile import find_publication
from why_swap import Block
from check_source import latest_due_day
from should_prepare import resumable
from publication_receipt import verified_receipt
from test_publication_receipt import result,audit,STAMP,SHA,HASH,RUN
class ScheduledRecovery(unittest.TestCase):
    def test_quote_expired_while_reserving(self):
        a=replace(asset(),quote_expires_at=NOW+timedelta(seconds=2))
        times=iter([NOW,NOW,NOW+timedelta(seconds=3)])
        ledger=Mock(); ledger.reserve.return_value="coinoswap-facebook-daily-rates-"+a.date_sast
        meta=FakeMeta()
        r=publish_once(a,pinned_commit=COMMIT,token=SECRET,environ=ENV,approval_phrase=APPROVAL_PHRASE,
                       reservation=ledger,opener=meta,clock=lambda:next(times))
        self.assertEqual(r.status,"RESERVED_NO_POST")
        self.assertFalse(any(req.get_method()=="POST" for req,_ in meta.requests))
    def test_eligible_source_resume(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t); day="2026-12-02"; target=day+"T11:30:00+02:00"; now=datetime.fromisoformat(target)
            manifest={"date_sast":day,"target_sast":target,"status":"VALIDATED","experiment":{"eligible":True,"mode":"RANDOMIZED"}}
            (root/(day+".json")).write_text(json.dumps(manifest));(root/(day+".png")).touch()
            self.assertTrue(resumable(now,root))
            self.assertFalse(resumable(now+timedelta(seconds=61),root))
            manifest["experiment"]["mode"]="MANUAL_RECOVERY"
            (root/(day+".json")).write_text(json.dumps(manifest))
            self.assertFalse(resumable(now,root))
    def test_ambiguous_reconciliation_is_read_only(self):
        item={"message":"approved","id":"1_2","created_time":"2026-12-02T10:30:04+02:00",
              "attachments":{"data":[{"type":"photo","target":{"id":"3"}}]}}
        self.assertEqual(find_publication({"data":[item]},"approved","2026-12-02")[:2],("1_2","3"))
        for feed in ({"data":[]},{"data":[item,item]},{"data":[item],"paging":{"next":"more"}}):
            with self.assertRaises(Block): find_publication(feed,"approved","2026-12-02")
    def test_verified_receipt_can_be_saved_later(self):
        record=dict(result(),sent_at_sast=STAMP.isoformat(),verified_at_sast=(STAMP+timedelta(seconds=3)).isoformat())
        receipt=verified_receipt(record,audit(),source_commit=SHA,github_run_id=RUN,at_sast=STAMP+timedelta(days=1))
        self.assertEqual(receipt["published_at_sast"],STAMP.isoformat())
    def test_prior_day_after_midnight(self):
        self.assertEqual(latest_due_day(datetime.fromisoformat("2026-12-02T05:10:00+02:00"),14,55),"2026-12-01")
