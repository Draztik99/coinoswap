"""Duplicate-safe automatic recovery of missed Facebook Daily Prices.

The permanent date tag is never deleted. An explicitly proven pre-send abort
can append a no-send marker and authorize the next numbered attempt. A crash,
unknown send outcome, lookup failure or existing receipt NEVER permits resend.
"""
from datetime import date, datetime, timedelta
from pathlib import Path
import os
import subprocess
import sys
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'daily-rates'))
sys.path.insert(0,str(ROOT/'social-publisher'))
from posting_slots import slot_for_date
from schedule_policy import holiday
from tag_ledger import TagReservation, ReservationBlocked, TAG_PREFIX

SAST=ZoneInfo('Africa/Johannesburg')
MAX_RETRIES=3

def recovery_due(now, root=Path('docs/daily-rates')):
    if now.tzinfo is None or now.utcoffset() is None:
        return False
    now=now.astimezone(SAST)
    if holiday(now):
        return False
    h,m=slot_for_date(now.date())
    target=now.replace(hour=h,minute=m,second=0,microsecond=0)
    cutoff=now.replace(hour=19,minute=50,second=0,microsecond=0)
    return (target+timedelta(minutes=3)<=now<=cutoff and
            not (Path(root)/'facebook-publications'/(now.date().isoformat()+'.json')).exists())

class DailyRateReservation:
    def __init__(self, repository, *, allow_retry=False):
        self.repository=Path(repository)
        self.ledger=TagReservation(self.repository)
        self.allow_retry=allow_retry
        self.active_tag=None

    def exists(self, tag):
        try:
            result=subprocess.run(['git','ls-remote','--exit-code','--refs','origin','refs/tags/'+tag],
                                  cwd=self.repository,capture_output=True,timeout=15)
        except (OSError,subprocess.TimeoutExpired):
            raise ReservationBlocked('reservation lookup unavailable') from None
        if result.returncode not in (0,2):
            raise ReservationBlocked('reservation lookup unavailable')
        return result.returncode==0

    def next_tag(self, day):
        try:
            if date.fromisoformat(day).isoformat()!=day: raise ValueError()
        except (ValueError,TypeError):
            raise ReservationBlocked('invalid recovery date') from None
        base=TAG_PREFIX+day
        if not self.allow_retry:
            return base
        for attempt in range(MAX_RETRIES+1):
            tag=base if attempt==0 else base+'-retry-'+str(attempt)
            if not self.exists(tag):
                return tag
            if not self.exists(tag+'-no-send'):
                raise ReservationBlocked('reserved delivery unresolved; reconciliation required')
        raise ReservationBlocked('proven no-send retry limit reached')

    def reserve(self, day):
        tag=self.next_tag(day)
        self.ledger._reserve_tag(tag,request_id=None)
        self.active_tag=tag
        # Keep the historical receipt/date identity. Numbered tags record retries.
        return TAG_PREFIX+day

    def record_no_send(self):
        if not self.active_tag:
            raise ReservationBlocked('no confirmed active reservation')
        self.ledger._reserve_tag(self.active_tag+'-no-send',request_id=None)

def main():
    now=datetime.now(SAST)
    due=recovery_due(now)
    if due:
        try:
            DailyRateReservation(Path.cwd(),allow_retry=True).next_tag(now.date().isoformat())
        except ReservationBlocked as exc:
            print('::warning::Automatic recovery held: '+str(exc))
            due=False
    output=os.environ.get('GITHUB_OUTPUT')
    if output:
        with open(output,'a') as f:
            f.write('due='+str(due).lower()+'\n')
    print('Fresh same-day Facebook recovery due:',due)

if __name__=='__main__':
    main()
