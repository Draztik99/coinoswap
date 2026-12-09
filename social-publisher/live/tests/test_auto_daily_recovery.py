"""Fault injection: recover proven no-send failures, never replay uncertain sends."""
import sys
import tempfile
import unittest
from datetime import datetime,timedelta
from pathlib import Path
from unittest.mock import Mock,patch
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'social-publisher/live'))
sys.path.insert(0,str(ROOT/'daily-rates'))
from daily_recovery import DailyRateReservation,recovery_due,ReservationBlocked,TAG_PREFIX,SAST
from posting_slots import slot_for_date
from facebook_once import publish_once,APPROVAL_PHRASE
from test_facebook_once import FakeMeta,asset,COMMIT,SECRET,NOW,ENV
import prepare_rates

DAY='2026-11-25'
BASE=TAG_PREFIX+DAY

class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.tags=set()

    def ledger(self,allow=True):
        ledger=DailyRateReservation(self.root,allow_retry=allow)
        ledger.exists=lambda tag:tag in self.tags
        def push(tag,**kw):
            if tag in self.tags: raise ReservationBlocked('already reserved')
            self.tags.add(tag)
            return tag
        ledger.ledger=Mock()
        ledger.ledger._reserve_tag.side_effect=push
        return ledger

    def test_missed_original_slot_recovers_even_without_original_artwork(self):
        now=datetime(2026,12,9,12,tzinfo=SAST)
        h,m=slot_for_date(now.date())
        now=now.replace(hour=h,minute=m)
        self.assertFalse(recovery_due(now+timedelta(minutes=2),self.root))
        self.assertTrue(recovery_due(now+timedelta(minutes=3),self.root))
        self.assertTrue(recovery_due(now.replace(hour=19,minute=50),self.root))
        self.assertFalse(recovery_due(now.replace(hour=20,minute=0),self.root))

    def test_receipt_and_holiday_suppress_recovery(self):
        now=datetime(2026,12,9,17,tzinfo=SAST)
        folder=self.root/'facebook-publications'
        folder.mkdir()
        (folder/'2026-12-09.json').write_text('{}')
        self.assertFalse(recovery_due(now,self.root))
        self.assertFalse(recovery_due(now.replace(day=25),self.root))
        self.assertFalse(recovery_due(datetime(2027,1,1,17,tzinfo=SAST),self.root))

    def test_expiry_after_reservation_then_new_attempt_reaches_publication(self):
        first=self.ledger(False)
        meta=FakeMeta()
        moments=iter([NOW,NOW,NOW+timedelta(minutes=2)])
        result=publish_once(asset(),pinned_commit=COMMIT,token=SECRET,environ=ENV,
                            approval_phrase=APPROVAL_PHRASE,reservation=first,opener=meta,
                            clock=lambda:next(moments))
        self.assertEqual(result.status,'RESERVED_NO_POST')
        self.assertEqual(sum(r.get_method()=='POST' for r,_ in meta.requests),0)
        first.record_no_send()
        second=self.ledger()
        meta=FakeMeta()
        result=publish_once(asset(),pinned_commit=COMMIT,token=SECRET,environ=ENV,
                            approval_phrase=APPROVAL_PHRASE,reservation=second,opener=meta,
                            clock=lambda:NOW,recovery=True)
        self.assertEqual(result.status,'PUBLISHED')
        self.assertEqual(sum(r.get_method()=='POST' for r,_ in meta.requests),1)
        self.assertEqual(second.active_tag,BASE+'-retry-1')
        with self.assertRaises(ReservationBlocked):
            self.ledger().reserve(DAY)

    def test_unknown_or_crash_never_retries(self):
        first=self.ledger(False)
        first.reserve(DAY)
        with self.assertRaisesRegex(ReservationBlocked,'unresolved'):
            self.ledger().reserve(DAY)

    def test_no_send_proof_failure_never_unlocks(self):
        first=self.ledger(False)
        first.reserve(DAY)
        first.ledger._reserve_tag.side_effect=ReservationBlocked('push failed')
        with self.assertRaises(ReservationBlocked):first.record_no_send()
        with self.assertRaises(ReservationBlocked):self.ledger().reserve(DAY)

    def test_bounded_retry_chain(self):
        for i in range(4):
            attempt=self.ledger()
            attempt.reserve(DAY)
            attempt.record_no_send()
        with self.assertRaisesRegex(ReservationBlocked,'limit'):
            self.ledger().reserve(DAY)

    def test_concurrent_recovery_attempt_cannot_reserve_same_tag(self):
        first=self.ledger()
        second=self.ledger()
        tag=first.next_tag(DAY)
        self.assertEqual(second.next_tag(DAY),tag)
        first.reserve(DAY)
        with self.assertRaises(ReservationBlocked):second.reserve(DAY)

    def test_market_timeout_then_fresh_pair_recovers(self):
        now=datetime.now(SAST)
        values={sym:{'usd':100.,'updated_sast':now.isoformat()} for sym in prepare_rates.COINS}
        with patch.object(prepare_rates,'cmc',side_effect=[prepare_rates.Block('timeout'),values]) as read,patch.object(prepare_rates,'kraken',return_value=values),patch.object(prepare_rates,'datetime',wraps=datetime) as clock:
            clock.now.return_value=now
            wait=Mock()
            self.assertEqual(prepare_rates.emergency_quotes('test',wait=wait),(values,values))
            self.assertEqual(read.call_count,2)
            wait.assert_called_once_with(10)

    def test_persistent_stale_quotes_never_become_valid(self):
        now=datetime.now(SAST)
        stale={sym:{'usd':100.,'updated_sast':(now-timedelta(minutes=5)).isoformat()} for sym in prepare_rates.COINS}
        with patch.object(prepare_rates,'cmc',return_value=stale) as read,patch.object(prepare_rates,'kraken',return_value=stale):
            with self.assertRaises(prepare_rates.Block):
                prepare_rates.emergency_quotes('test',wait=Mock())
            self.assertEqual(read.call_count,3)

    def test_workflow_rechecks_under_shared_lock_and_keeps_single_send(self):
        s=(ROOT/'.github/workflows/facebook-auto-fresh-recovery.yml').read_text()
        self.assertEqual(s.count('python social-publisher/live/daily_recovery.py'),2)
        self.assertIn('group: coinoswap-daily-rates',s)
        self.assertIn("vars.COINOSWAP_FB_DAILY_PAUSED != 'true'",s)
        self.assertEqual(s.count('publish_cli.py --publish --recovery'),1)
        self.assertIn('COINOSWAP_RATES_AUTO_RECOVERY',s)
        self.assertNotIn('git push --force',s)

if __name__=='__main__':unittest.main()
