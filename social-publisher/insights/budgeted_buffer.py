"""Bound analytics requests only. Publishing is never called."""
import json
from datetime import datetime
from pathlib import Path
from model import SAST
import buffer_channel_summary
import instagram_buffer,linkedin_buffer,x_buffer
from client import Buffer,Block
class BudgetedBuffer(Buffer):
    def __init__(self,*a,limit=18,**kw):
        super().__init__(*a,**kw)
        self.limit=limit;self.used=0;self.blocked=False;self.channel_start=0;self.channel_limit=6
    def request(self,url,payload,headers=None):
        if url!='https://api.buffer.com' or not json.loads(payload)['query'].lstrip().startswith('query'):
            raise Block('Only read queries permitted')
        if self.blocked or self.used>=self.limit or self.used-self.channel_start>=self.channel_limit:raise Block('Analytics budget exhausted')
        self.used+=1
        try:return super().request(url,payload,headers)
        except Block as e:
            if 'HTTP 429' in str(e):self.blocked=True
            raise
def main():
    api=BudgetedBuffer();failed=False
    checks={}
    health=Path('docs/social-analytics/buffer-collection-health.json')
    for name,collector in [('instagram',instagram_buffer.collect),('linkedin',linkedin_buffer.collect),('x-delivery-only',x_buffer.reconcile_pending)]:
        api.channel_start=api.used
        # Reallocate unused delivery-only allowance; global 18 stays fixed.
        api.channel_limit=7 if name in ('instagram','linkedin') else 4
        channel_failed=False
        if name in buffer_channel_summary.CHANNELS:
            try:
                summary=buffer_channel_summary.save(api,name,datetime.now(SAST))
                print(name,'channel summary refreshed; provider metrics:',len(summary['metrics']))
            except Exception:
                print(name,'channel summary unavailable; prior summary retained');failed=True;channel_failed=True
        try:
            result=collector(api=api);print(name,json.dumps(result));channel_failed=channel_failed or bool(result.get('failures'));failed=failed or channel_failed
        except Exception:
            print(name,'read-only collection unavailable');failed=True;channel_failed=True
        if name in ('instagram','linkedin'):
            checks[name]={'at':datetime.now(SAST).isoformat(timespec='seconds'),'status':'partial' if channel_failed else 'ok'}
            health.parent.mkdir(parents=True,exist_ok=True)
            temp=health.with_suffix('.tmp');temp.write_text(json.dumps(checks,sort_keys=True)+'\n');temp.replace(health)
    print('Buffer analytics requests:',api.used,'of',api.limit)
    return 2 if failed else 0
if __name__=='__main__':raise SystemExit(main())
