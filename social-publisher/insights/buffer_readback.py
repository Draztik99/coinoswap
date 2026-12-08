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


# Fixed, bounded exact-ID reads for analytics only. Do not alter publishing
# scans or their duplicate checks. Each GraphQL alias uses a variable.
def exact_posts(api, records, now, *, max_batches=2, batch_size=20):
    from client import POST_FIELDS
    import re
    if not 1<=max_batches<=2 or not 1<=batch_size<=20:
        raise Block('Invalid analytics batch limit')
    eligible=[]
    for path,row in records:
        if row['status']=='FAILED':
            continue
        if row['status']=='PUBLISHED' and now-datetime.fromisoformat(row['published_at_sast'])>timedelta(days=30):
            continue
        pid=row['buffer_post_id']
        if not re.fullmatch(r'[a-zA-Z0-9_-]{6,100}',pid):
            raise Block('Invalid analytics receipt ID')
        eligible.append(row)
    # Always prioritize pending delivery. Rotate published IDs if the history
    # exceeds two bounded batches, rather than starving older receipts.
    pending=sorted({r['buffer_post_id'] for r in eligible if r['status']=='ACCEPTED'})
    published=sorted({r['buffer_post_id'] for r in eligible if r['status']=='PUBLISHED'}-set(pending))
    capacity=max_batches*batch_size
    recent_ids={r['buffer_post_id'] for r in eligible if r['status']=='PUBLISHED' and now-datetime.fromisoformat(r['published_at_sast'])<=timedelta(hours=48)}
    recent=[i for i in published if i in recent_ids]
    older=[i for i in published if i not in recent_ids]
    spare=max(0,capacity-len(pending)-len(recent))
    if older and len(older)>spare:
        offset=(int(now.timestamp()//14400)*max(1,spare))%len(older)
        older=older[offset:]+older[:offset]
    published=recent+older
    ids=(pending+published)[:capacity]
    by_id={};failed=0
    fields=POST_FIELDS+' metrics { type name value unit } metricsUpdatedAt'
    for start in range(0,len(ids),batch_size):
        chunk=ids[start:start+batch_size]
        names=[f'p{i}' for i in range(len(chunk))]
        query='query CoinoSwapExactInsights('+','.join('$'+n+': PostInput!' for n in names)+') { '+' '.join(n+': post(input:$'+n+') { '+fields+' }' for n in names)+' }'
        variables={n:{'id':pid} for n,pid in zip(names,chunk)}
        try:
            data=api.graphql(query,variables)
        except Block:
            failed+=len(chunk)
            continue
        for n,pid in zip(names,chunk):
            item=data.get(n)
            if isinstance(item,dict) and item.get('id')==pid:
                by_id[pid]=item
            else:
                failed+=1
    return by_id,failed,len(pending)+len(published)-len(ids)
