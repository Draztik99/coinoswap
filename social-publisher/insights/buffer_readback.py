"""Read-only Buffer collector helpers. Required identity lookups precede optional metrics retries."""
from datetime import datetime, timedelta
import math
from client import Block

def prioritize(records, by_id):
    return sorted(records, key=lambda pair: (
        pair[1]['buffer_post_id'] not in by_id,
        pair[1]['status']=='ACCEPTED',
        pair[1]['date_sast']), reverse=True)

def read_post(api, row, batch, now, *, grace_hours):
    pid=row['buffer_post_id']
    if batch is None:
        return api.post(pid, metrics=True), False
    raw=batch.get('metrics') or []
    positive=any(isinstance(m,dict) and m.get('unit')=='count'
                 and type(m.get('value')) in (int,float) and math.isfinite(m['value']) and m['value']>0
                 for m in raw)
    if (row['status']=='PUBLISHED' and
        now-datetime.fromisoformat(row['published_at_sast'])<timedelta(hours=grace_hours)
        and not positive):
        try:
            return api.post(pid,metrics=True),False
        except Block:
            # A rate limit or provider refusal of the optional request does
            # not invalidate the existing batch response. Caller still verifies
            # identity and records the deferred retry as partial collection.
            return batch,True
    return batch,False
