"""Bound analytics requests only. Publishing is never called."""
import json
import instagram_buffer,linkedin_buffer,x_buffer
from client import Buffer,Block
class BudgetedBuffer(Buffer):
    def __init__(self,*a,limit=18,**kw):
        super().__init__(*a,**kw)
        self.limit=limit;self.used=0;self.blocked=False;self.channel_start=0
    def request(self,url,payload,headers=None):
        if url!='https://api.buffer.com' or not json.loads(payload)['query'].lstrip().startswith('query'):
            raise Block('Only read queries permitted')
        if self.blocked or self.used>=self.limit or self.used-self.channel_start>=6:raise Block('Analytics budget exhausted')
        self.used+=1
        try:return super().request(url,payload,headers)
        except Block as e:
            if 'HTTP 429' in str(e):self.blocked=True
            raise
def main():
    api=BudgetedBuffer();failed=False
    for name,collector in [('instagram',instagram_buffer.collect),('linkedin',linkedin_buffer.collect),('x-delivery-only',x_buffer.reconcile_pending)]:
        api.channel_start=api.used
        try:
            result=collector(api=api);print(name,json.dumps(result));failed=failed or bool(result.get('failures'))
        except Exception:
            print(name,'read-only collection unavailable');failed=True
    print('Buffer analytics requests:',api.used,'of',api.limit)
    return 2 if failed else 0
if __name__=='__main__':raise SystemExit(main())
