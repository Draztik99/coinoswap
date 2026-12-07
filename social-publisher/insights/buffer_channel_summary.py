"""Read provider channel aggregates separately from receipt-level metrics.
Only approved Instagram/LinkedIn aggregate counts/rates, no raw payloads,
credentials, post text, private X metrics or individual user information.
"""
from datetime import datetime,timedelta
from pathlib import Path
import json,math
from model import SAST
from instagram_buffer import CHANNEL_ID as IG, ORGANIZATION_ID
from linkedin_buffer import CHANNEL_ID as LI

CHANNELS={"instagram":IG,"linkedin":LI}
COUNTS={"postCount","reactions","comments","reach","views","impressions"}
QUERY="""query CoinoSwapChannelSummary($input: AggregatedPostMetricsInput!) {
  aggregatedPostMetrics(input:$input) { metrics { type value unit } metricsUpdatedAt }
}"""
def collect(api,platform,now):
    end=now.astimezone(SAST).date()
    start=end-timedelta(days=29)
    payload=api.graphql(QUERY,{"input":{"organizationId":ORGANIZATION_ID,
       "channelIds":[CHANNELS[platform]],"startDateTime":start.isoformat()+"T00:00:00Z",
       "endDateTime":end.isoformat()+"T00:00:00Z"}})["aggregatedPostMetrics"]
    return parse(payload,platform,now)

def parse(payload,platform,now):
    end=now.astimezone(SAST).date()
    start=end-timedelta(days=29)
    stamp=payload.get("metricsUpdatedAt")
    if not stamp: raise ValueError("No aggregate measurement timestamp")
    at=datetime.fromisoformat(stamp.replace("Z","+00:00"))
    if at.utcoffset() is None or at>now+timedelta(minutes=1): raise ValueError("Invalid measurement timestamp")
    metrics={}
    for item in payload["metrics"]:
        kind,value,unit=item.get("type"),item.get("value"),item.get("unit")
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=10**12:continue
        if kind in COUNTS and unit=="count" and int(value)==value:metrics[kind]=int(value)
        if kind=="engagementRate" and unit=="percentage":metrics[kind]=float(value)
    if "postCount" not in metrics:raise ValueError("Missing aggregate count")
    return dict(platform=platform,start=start.isoformat(),end=end.isoformat(),
        collected_at=at.astimezone(SAST).isoformat(timespec="seconds"),metrics=metrics)

def save(api,platform,now,docs=Path("docs")):
    report=collect(api,platform,now)
    return persist(report,platform,docs)

def persist(report,platform,docs=Path("docs")):
    path=Path(docs)/"social-analytics"/("buffer-summary-"+platform+".json")
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)
    return report


def save_combined(api,now,docs=Path('docs')):
    end=now.astimezone(SAST).date();start=end-timedelta(days=29)
    def params(platform):
        return dict(organizationId=ORGANIZATION_ID,channelIds=[CHANNELS[platform]],startDateTime=start.isoformat()+'T00:00:00Z',endDateTime=end.isoformat()+'T00:00:00Z')
    fields=' { metrics { type value unit } metricsUpdatedAt } '
    query='query CoinoSwapCombinedSummaries($ig: AggregatedPostMetricsInput!, $li: AggregatedPostMetricsInput!) { instagram: aggregatedPostMetrics(input:$ig)'+fields+'linkedin: aggregatedPostMetrics(input:$li)'+fields+'}'
    payload=api.graphql(query,{'ig':params('instagram'),'li':params('linkedin')})
    saved=[]
    for platform in CHANNELS:
        try:
            persist(parse(payload[platform],platform,now),platform,docs);saved.append(platform)
        except (ValueError,KeyError,TypeError,AttributeError):
            pass # Preserve prior independently verified summary.
    return saved
