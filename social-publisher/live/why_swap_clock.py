"""Read a dated backup signal and release only the normal weekday publisher."""
import json
import os
import time
from datetime import datetime, time as local_time
from pathlib import Path
from zoneinfo import ZoneInfo

import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from schedule_policy import holiday

SAST = ZoneInfo("Africa/Johannesburg")


def delay_for(request, now):
    now = now.astimezone(SAST)
    day = now.date().isoformat()
    if request == {"date_sast": day, "mode": "verify"}:
        return None
    if request != {"date_sast": day, "mode": "scheduled"}:
        raise ValueError("Invalid or expired Why Swap clock request")
    if now.weekday() >= 5 or not local_time(9, 45) <= now.time() < local_time(10, 28):
        raise ValueError("Outside the Why Swap preparation window")
    opens = now.replace(hour=10, minute=10, second=0, microsecond=0)
    return max(0, (opens - now).total_seconds())


def main():
    request = json.loads(Path("ops/why-swap-clock.json").read_text())
    if request.get('mode')=='scheduled' and holiday(datetime.now(SAST)):
        print('Holiday blackout; no publisher wakeup')
        return
    delay = delay_for(request, datetime.now(SAST))
    if delay is None:
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            print("day=" + request["date_sast"], file=output)
            print("read_only=true", file=output)
        print("Read-only publisher verification requested.")
        return
    if delay:
        time.sleep(delay)
    now = datetime.now(SAST)
    if delay_for(request, now) != 0:
        raise ValueError("Why Swap preparation window has not opened")
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("day=" + now.date().isoformat(), file=output)


if __name__ == "__main__":
    main()
