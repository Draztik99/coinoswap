"""Read-only Buffer analytics with a six-request cap and publishing reserve."""
import argparse,json,re
from datetime import datetime,timedelta
from pathlib import Path
from model import SAST
import buffer_channel_summary
import instagram_buffer,linkedin_buffer,x_buffer
from client import Buffer,Block,CHANNEL_FIELDS,ORGANIZATION_ID,CHANNEL_ID

LIMIT=6
RESERVE={900:20,86400:100,2592000:1200}
HEALTH=Path('docs/social-analytics/buffer-collection-health.json')
USAGE=Path('docs/social-analytics/buffer-api-usage.json')

def limits(headers):
    """Read only numeric quota information; never retain partition keys or raw headers."""
    def entries(name):
        return ','.join(headers.get_all(name) or []) if headers is not None else ''
    policy={}
    for item in entries('RateLimit-Policy').split(','):
        name=re.search(r'"([^"]+)"',item);q=re.search(r';\s*q=(\d+)',item);w=re.search(r';\s*w=(\d+)',item)
        if name and q and w and int(w[1]) in RESERVE and 0<int(q[1])<=1000000:
            policy[name[1]]=(int(q[1]),int(w[1]))
    out={}
    for item in entries('RateLimit').split(','):
        name=re.search(r'"([^"]+)"',item);r=re.search(r';\s*r=(\d+)',item);t=re.search(r';\s*t=(\d+)',item)
        if name and r and t and name[1] in policy:
            quota,window=policy[name[1]]
            if 0<=int(r[1])<=quota and 0<=int(t[1])<=window:
                out[str(window)]={'quota':quota,'remaining':int(r[1]),'reset_seconds':int(t[1])}
    return out

def save(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value,sort_keys=True)+'\n');temp.replace(path)

class BudgetedBuffer(Buffer):
    def __init__(self,*a,limit=LIMIT,**kw):
        super().__init__(*a,**kw)
        self.limit=min(LIMIT,limit);self.used=0;self.blocked=False
        self.channel_start=0;self.channel_limit=self.limit
        self.windows={};self.observed_at=None;self.stop_reason=None
    def _observe_rate_limits(self,headers):
        current=limits(headers)
        if set(current)!=set(map(str,RESERVE)):
            self.blocked=True;self.stop_reason='quota_headers_unavailable'
            return
        self.windows=current;self.observed_at=datetime.now(SAST).isoformat(timespec='seconds')
        if any(v['remaining']<=RESERVE[int(k)] for k,v in current.items()):
            self.blocked=True;self.stop_reason='publishing_reserve'
    def request(self,url,payload,headers=None):
        if url!='https://api.buffer.com' or not json.loads(payload)['query'].lstrip().startswith('query'):
            raise Block('Only read queries permitted')
        if self.blocked or self.used>=self.limit or self.used-self.channel_start>=self.channel_limit:
            raise Block('Analytics budget exhausted')
        self.used+=1
        try:
            data=super().request(url,payload,headers)
            if any(e.get('extensions',{}).get('code')=='RATE_LIMIT_EXCEEDED' for e in (data.get('errors') or []) if isinstance(e,dict)):
                self.blocked=True;self.stop_reason='rate_limited'
            return data
        except Block as e:
            if 'HTTP 429' in str(e):self.blocked=True;self.stop_reason='rate_limited'
            raise
    def allocate(self,count):
        self.channel_start=self.used;self.channel_limit=max(0,min(count,self.limit-self.used))

def targets(api):
    data=api.graphql('query CoinoSwapSharedTargets($input: ChannelsInput!) { account { organizations { id } } channels(input:$input) { '+CHANNEL_FIELDS+' } }',{'input':{'organizationId':ORGANIZATION_ID}})
    # Previous Instagram discovery checked all organizations. Fail closed if scope changes.
    orgs=data['account']['organizations']
    if len(orgs)!=1 or orgs[0]['id']!=ORGANIZATION_ID:raise Block('Unexpected Buffer organization scope')
    channels=data['channels'];out={}
    ig=[c for c in channels if c.get('service')=='instagram' and c.get('name','').lstrip('@').lower()=='coinoswap']
    if len(ig)==1:
        c=ig[0]
        if c.get('id')==CHANNEL_ID and c.get('organizationId')==ORGANIZATION_ID and c.get('type')!='profile' and all(c.get(k) is False for k in ('isDisconnected','isLocked','isQueuePaused')) and {'scheduleUpdates','viewInsights'}.issubset(c.get('allowedActions',[])) and c.get('externalLink','').rstrip('/').lower() in ('https://instagram.com/coinoswap','https://www.instagram.com/coinoswap'):
            out['instagram']=c
    li=[c for c in channels if c.get('id')==linkedin_buffer.CHANNEL_ID and c.get('organizationId')==ORGANIZATION_ID and c.get('service')=='linkedin' and c.get('type')=='page' and c.get('externalLink','').rstrip('/')==linkedin_buffer.PAGE]
    if len(li)==1 and li[0].get('isDisconnected') is False and 'viewInsights' in li[0].get('allowedActions',[]):
        out['linkedin']=li[0]
    return out

def load(path):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}

def main():
    parser=argparse.ArgumentParser();parser.add_argument("--automatic",action="store_true");args=parser.parse_args()
    now=datetime.now(SAST);prior=load(USAGE);checks=load(HEALTH)
    # One collection attempt per four-hour slot, even after a partial or manual run.
    slot=int((now.timestamp()-2*3600)//14400)
    if prior.get('slot')==slot:
        print('Buffer collection slot already attempted; no requests');return 0
    # The first exact-ID pilot may run in the next unused slot. Until that
    # strategy is verified on both channels, keep the old twice-daily cadence.
    validated=prior.get('exact_batch_validated') is True
    if args.automatic and not validated and prior.get('strategy')=='exact_v2' and now.hour//4 not in (2,5):
        print('Four-hour schedule awaiting successful exact-ID validation');return 0
    # Never consume a known publishing reserve until its provider window has reset.
    try:
        at=datetime.fromisoformat(prior['observed_at'])
        windows=prior['windows']
        if any(v['remaining']<=RESERVE[int(k)] and now<at+timedelta(seconds=v['reset_seconds']) for k,v in windows.items() if int(k) in RESERVE):
            print('Buffer analytics deferred; publishing reserve protected');return 0
    except (KeyError,ValueError,TypeError,AttributeError):pass
    api=BudgetedBuffer();failed=False;valid={}
    # Reserve before I/O in the local job; the shared workflow concurrency serializes collectors.
    # Persist sanitized outcomes in the workflow even when provider requests fail.
    usage=dict(slot=slot,attempted_at=now.isoformat(timespec='seconds'),requests=0,run_limit=LIMIT,status='attempted',strategy='exact_v2',exact_batch_validated=validated,windows=prior.get('windows',{}),observed_at=prior.get('observed_at'))
    save(USAGE,usage)
    try:
        api.allocate(1);valid=targets(api)
    except Exception:
        print('Shared channel verification unavailable');failed=True
    # One pending X delivery read first if needed; never request X analytics.
    pending=False
    try:
        pending=any(r['status']=='ACCEPTED' for _,r in x_buffer.load_records(Path('docs')))
        if pending:
            api.allocate(1);result=x_buffer.reconcile_pending(api=api)
            failed=failed or bool(result.get('failures'))
    except Exception:failed=True
    # Both platforms get a reserved exact-ID batch read. No per-post retries.
    verified={}
    for name,collector in [('instagram',instagram_buffer.collect),('linkedin',linkedin_buffer.collect)]:
        channel_failed=False
        try:
            if name not in valid:raise Block('Shared channel verification unavailable')
            batches=1 if pending and name=='instagram' else 2
            api.allocate(batches)
            result=collector(api=api,verified_channel=valid[name],exact_batches=batches);print(name,json.dumps(result))
            verified[name]=result.get('verified',0)
            channel_failed=bool(result.get('failures'))
        except Exception:
            print(name,'read-only collection unavailable');channel_failed=True
        checks[name]={'at':datetime.now(SAST).isoformat(timespec='seconds'),'status':'partial' if channel_failed else 'ok'}
        failed=failed or channel_failed
    # Keep aggregate calls independent from post collection; fixed aliases save a request.
    if len(valid)==2:
        try:
            api.allocate(1)
            saved=buffer_channel_summary.save_combined(api,now)
            for name in ('instagram','linkedin'):
                if name not in saved:checks[name]['status']='partial';failed=True
        except Exception:
            print('Combined summary unavailable; previous summaries retained')
            for name in ('instagram','linkedin'):checks[name]['status']='partial'
            failed=True
    else:failed=True
    save(HEALTH,checks)
    # A provider-confirmed read of both platforms and their summaries unlocks
    # the faster cadence. Missing provider metrics remain N/A, not fabricated.
    validated=validated or (not failed and not api.blocked and all(verified.get(p,0)>0 for p in ('instagram','linkedin')))
    usage.update(requests=api.used,status=api.stop_reason or ('partial' if failed else 'ok'),exact_batch_validated=validated)
    if api.observed_at:usage.update(windows=api.windows,observed_at=api.observed_at)
    save(USAGE,usage)
    print('Buffer analytics requests:',api.used,'of',api.limit,'status:',usage['status'])
    return 2 if failed or api.blocked else 0

if __name__=='__main__':raise SystemExit(main())
