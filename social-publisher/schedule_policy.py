"""Shared SAST campaign calendar and receipt-backed Why Swap cooldown."""
from datetime import date, datetime, timedelta
from pathlib import Path
import json
import re
from zoneinfo import ZoneInfo

SAST=ZoneInfo("Africa/Johannesburg")
BLACKOUT={(12,25),(1,1)}
MIN_REPEAT_DAYS=14
WEEKLY_TARGET=(15,0)
WEEKLY_PREWARM_MINUTES=25
CHANNELS=("facebook","instagram","telegram","linkedin","x")

def holiday(day):
    if isinstance(day,datetime):
        if day.tzinfo is not None: day=day.astimezone(SAST)
        day=day.date()
    if isinstance(day,str): day=date.fromisoformat(day)
    return (day.month,day.day) in BLACKOUT

def ticker(key):
    match=re.fullmatch(r"[0-9]{2,}-([A-Z0-9]+)",str(key))
    if not match: raise ValueError("Invalid campaign asset key")
    return 'GRAM' if match.group(1)=='TON' else match.group(1)

def repeat_allowed(root, key, day):
    """Same-day cross-channel copies are one campaign, not repeat campaigns.
    An earlier publication or uncertain accepted/failed send blocks the ticker
    for at least 14 calendar days. Historical receipts are never rewritten.
    """
    if isinstance(day,str): day=date.fromisoformat(day)
    if holiday(day): return False
    asset=ticker(key)
    for channel in CHANNELS:
        for path in (Path(root)/(channel+"-publications")).glob("*.json"):
            row=json.loads(path.read_text())
            prior=row.get("coin_key")
            if not prior or ticker(prior)!=asset: continue
            if row.get("status") not in ("PUBLISHED","ACCEPTED","FAILED"): continue
            previous=date.fromisoformat(row["date_sast"])
            if previous==day and prior==key: continue
            if previous>day or (day-previous).days<MIN_REPEAT_DAYS: return False
    return True

# Shared same-day recovery policy; existing freshness and send locks stay intact.
RECOVERY_CUTOFF=(19,50)

def recovery_cutoff(now):
    return now.astimezone(SAST).replace(hour=RECOVERY_CUTOFF[0],minute=RECOVERY_CUTOFF[1],second=0,microsecond=0)

def weekly_prewarm_delay(now):
    """Return the wait to Friday's slot for a runner woken shortly before it."""
    if now.tzinfo is None or now.utcoffset() is None:
        return 0
    now=now.astimezone(SAST)
    if now.weekday()!=4 or holiday(now):
        return 0
    hour, minute=WEEKLY_TARGET
    target=now.replace(hour=hour,minute=minute,second=0,microsecond=0)
    if target-timedelta(minutes=WEEKLY_PREWARM_MINUTES)<=now<target:
        return (target-now).total_seconds()
    return 0


def due_campaigns(now):
    if now.tzinfo is None or now.utcoffset() is None: return []
    now=now.astimezone(SAST)
    if holiday(now) or now>recovery_cutoff(now): return []
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'daily-rates'))
    from posting_slots import slot_for_date
    h,m=slot_for_date(now.date())
    slots=(('daily-rates',h,m,True),('why-swap',10,30,now.weekday()<5),('weekly-gainers',*WEEKLY_TARGET,now.weekday()==4))
    return [series for series,h,m,enabled in slots if enabled and now>=now.replace(hour=h,minute=m,second=0,microsecond=0)]
