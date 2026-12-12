"""Verified native company post click observations, separate from outbound clicks.

Read-only: the source is a reviewed native company panel/export, not Buffer
zero-fill or inferred engagement. The share URL must match a verified receipt.
"""
import json
import re
from datetime import date
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[2]/"docs/social-analytics/linkedin-native-post-clicks.json"

def observations(posts, today, source=SOURCE):
    if not source.is_file():
        return []
    if source.is_symlink() or source.stat().st_size>256000:
        raise ValueError("Invalid LinkedIn native observation file")
    report=json.loads(source.read_text())
    if report.get("schema")!=1 or report.get("company_id")!="104669673":
        raise ValueError("Invalid LinkedIn company report")
    candidates={}
    for p in posts:
        if p.get("platform")=="linkedin":
            candidates.setdefault(p.get("public_url"),[]).append(p)
    matched={}
    activities={}
    for o in report["observations"]:
        day=date.fromisoformat(o["day"])
        observed=date.fromisoformat(o["observed_day"])
        url=o["receipt_url"]
        if not re.fullmatch(r"https://www\.linkedin\.com/feed/update/urn:li:share:[0-9]+",url) or not re.fullmatch(r"[0-9]+",o["activity_id"]):
            raise ValueError("Invalid LinkedIn post identity")
        if day>observed:
            raise ValueError("Invalid LinkedIn observation date")
        if observed>today:
            continue  # historical dashboard builds cannot see future observations
        if any(type(o[k]) is not int or not 0<=o[k]<=10**12 for k in ("clicks","impressions")):
            raise ValueError("Invalid native metric")
        if o["activity_id"] in activities and activities[o["activity_id"]]!=url:
            raise ValueError("Conflicting native LinkedIn post identity")
        activities[o["activity_id"]]=url
        rows=candidates.get(url,[])
        if not rows:
            continue
        if len(rows)!=1 or rows[0]["date_sast"]!=o["day"] or rows[0]["campaign_key"]!=o["campaign"]:
            raise ValueError("Native LinkedIn observation differs from publication receipt")
        previous=matched.get(url)
        if previous and previous["observed_day"]==o["observed_day"] and previous!=o:
            raise ValueError("Conflicting same-day native observations")
        if not previous or previous["observed_day"]<o["observed_day"]:
            matched[url]=o
    return list(matched.values())
