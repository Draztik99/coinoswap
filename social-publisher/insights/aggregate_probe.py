"""Read-only one-time aggregate capability test. Never exposes credentials or raw response."""
import json,math
from datetime import datetime,timedelta
from budgeted_buffer import BudgetedBuffer
from model import SAST
import instagram_buffer as ig,linkedin_buffer as li,x_buffer as x

ORG=li.ORG_ID
CHANNELS={'instagram':ig.CHANNEL_ID,'linkedin':li.CHANNEL_ID,'x':x.CHANNEL_ID}
FIELDS={'postCount','reactions','comments','impressions','reach','engagementRate','linkClicks','clicks','views','saves','shares','reposts'}
QUERY="""query CoinoSwapAggregateProbe($current: AggregatedPostMetricsInput!, $previous: AggregatedPostMetricsInput!) {
current: aggregatedPostMetrics(input: $current) { metrics { type value unit } metricsUpdatedAt }
previous: aggregatedPostMetrics(input: $previous) { metrics { type value unit } metricsUpdatedAt }
}"""
def safe(result):
    if not isinstance(result,dict) or not isinstance(result.get('metrics'),list):
        raise ValueError('Invalid aggregate response')
    metrics={}
    for m in result['metrics']:
        k=m.get('type');v=m.get('value')
        if k in FIELDS and type(v) in (int,float) and math.isfinite(v) and 0<=v<=10**12:
            metrics[k]=v
    return {'metric_types':sorted(metrics),'values':metrics,'metrics_updated_at':result.get('metricsUpdatedAt')}
def main():
    api=BudgetedBuffer(limit=3)
    today=datetime.now(SAST).date()
    for name,cid in CHANNELS.items():
        if api.blocked:break
        def window(start,end):
            return dict(organizationId=ORG,channelIds=[cid],startDateTime=start.isoformat()+'T00:00:00Z',endDateTime=end.isoformat()+'T00:00:00Z')
        try:
            data=api.graphql(QUERY,dict(current=window(today-timedelta(days=29),today),previous=window(today-timedelta(days=59),today-timedelta(days=30))))
            # Public logs report capability and availability only. Do not export account-wide figures to the public repo.
            for period in ('current','previous'):
                info=safe(data[period])
                print(json.dumps(dict(platform=name,period=period,status='supported',metric_types=info['metric_types'],has_timestamp=bool(info['metrics_updated_at']),has_nonzero_values=any(v>0 for v in info['values'].values()))))
        except Exception as exc:
            print(json.dumps(dict(platform=name,status='unavailable',reason=type(exc).__name__)))
    print('Aggregate test requests:',api.used,'of 3')
if __name__=='__main__':main()
