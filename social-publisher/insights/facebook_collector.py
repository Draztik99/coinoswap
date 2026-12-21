"""Read-only Meta Graph post analytics collector for verified CoinoSwap receipts.

Only fixed GET endpoints are contacted; all outputs are aggregate public-post
counts and metadata. No social POST, token persistence or URL redirects.
Nonavailable Meta insights are recorded as null, not silently set to zero.
"""
from __future__ import annotations

import json
import os
import re
import ssl
import sys
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPSHandler, ProxyHandler, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from facebook_health import GRAPH_ME_URL, _safe_token, _RejectRedirects
from facebook_page_auth import confirm_page_token_identity
from contracts import ContractRejected, META_API_VERSION
from receipts import facebook_verify_spec, verify_facebook_photo
from model import SAST, PAGE_ID, AnalyticsError, facebook_post_snapshot
from post_catalog import receipt_sources, load_receipts, ReceiptError

RECEIPT_DIR = Path("docs/daily-rates/facebook-publications")
OUTPUT_DIR = Path("docs/social-analytics/snapshots/facebook")
MAX_BYTES = 64_000
TOKEN_ENV = "COINOSWAP_FB_PAGE_ACCESS_TOKEN"
POST_FIELDS = "id,from{id},message"
METRICS = {"post_media_view": "views", "post_total_media_view_unique": "unique_viewers"}
MAX_AGE_DAYS = 32


def snapshot_filename(now: datetime) -> str:
    """Two immutable SAST observation windows per day, not fake zero values.

    The morning/afternoon snapshot and evening follow-up have different paths.
    A delayed retry within the SAME window is a no-op. Historical daily
    YYYY-MM-DD.json snapshots remain valid and are never overwritten.
    """
    now = now.astimezone(SAST)
    bucket = "early" if now.hour < 18 else "evening"
    # New metric contract gets its own observation; historical snapshots stay immutable.
    return now.date().isoformat() + "-" + bucket + "-audience.json"


class CollectorUnavailable(RuntimeError):
    def __init__(self,message,*,reason='collector_unavailable'):
        super().__init__(message)
        self.reason=reason


def graph_get(opener, *, url: str, token: str, allowlist: set[str]) -> dict:
    if url not in allowlist or not url.startswith("https://graph.facebook.com/"):
        raise CollectorUnavailable("unapproved Meta read endpoint")
    request = Request(url, method="GET", headers={
        "Authorization": "Bearer " + token, "Accept": "application/json",
        "User-Agent": "CoinoSwap-ReadOnly-Analytics/1.0",
    })
    with opener.open(request, timeout=12) as response:
        if getattr(response, "status", 200) != 200:
            raise CollectorUnavailable("Meta GET returned non-success")
        blob = response.read(MAX_BYTES + 1)
    if len(blob) > MAX_BYTES:
        raise CollectorUnavailable("Meta response exceeds limit")
    data = json.loads(blob.decode("utf-8"))
    if not isinstance(data, dict) or data.get("error"):
        raise CollectorUnavailable("Meta GET data invalid")
    return data


def _read_verified_photo(opener, receipt: dict, token: str) -> tuple[dict, str]:
    """Proven Meta photo readback: same endpoint as the live publisher receipt."""
    link = receipt.get("public_url")
    if not isinstance(link, str):
        raise CollectorUnavailable("Facebook receipt URL missing")
    parts = urlsplit(link)
    if parts.scheme != "https" or parts.hostname not in {"facebook.com", "www.facebook.com", "m.facebook.com"}:
        raise CollectorUnavailable("Facebook receipt host invalid")
    keys = parse_qs(parts.query)
    fbids = keys.get("fbid", [])
    if len(fbids) != 1 or not fbids[0].isdigit() or len(fbids[0]) > 25:
        raise CollectorUnavailable("verified Facebook photo ID unavailable")
    photo_id = fbids[0]
    spec = facebook_verify_spec(photo_id)
    url = spec.url + "?" + urlencode(spec.body)
    response = graph_get(opener, url=url, token=token, allowlist={url})
    verify_facebook_photo(photo_id, response, expected_post_id=receipt["provider_post_id"])
    return response, photo_id



# The provider returns a post-level link-click breakdown, not destination URLs.
# Attribute it only to posts whose message has exactly one recognizable web URL,
# and where that URL is the genuine CoinoSwap domain. Conservative exclusions
# are intentional; no generic post clicks or absent buckets become zero.
def website_only_message(message):
    if not isinstance(message,str) or len(message)>10000:
        return False
    tokens=re.findall(r'(?i)(?:https?://|www\.)[^\s<>"\x27]+|(?<![@\w.-])(?:[a-z0-9-]+\.)+[a-z]{2,63}(?:/[^\s<>"\x27]*)?',message)
    if len(tokens)!=1:
        return False
    raw=tokens[0].rstrip('.,;:!?)]}')
    try:
        u=urlsplit(raw if '://' in raw else 'https://'+raw)
        return u.scheme=='https' and u.hostname in ('coinoswap.com','www.coinoswap.com') and not u.username and not u.password and u.port is None
    except ValueError:
        return False

def lifetime_insight_value(response,metric):
    rows=response.get('data') if isinstance(response,dict) else None
    if not isinstance(rows,list):
        return None
    rows=[r for r in rows if isinstance(r,dict) and r.get('name')==metric and r.get('period')=='lifetime']
    if len(rows)!=1:return None
    values=rows[0].get('values')
    if not isinstance(values,list) or len(values)!=1 or not isinstance(values[0],dict):return None
    return values[0].get('value')


def link_click_count(response):
    breakdown=lifetime_insight_value(response,'post_clicks_by_type')
    if not isinstance(breakdown,dict):return None
    keys=[k for k in breakdown if isinstance(k,str) and k.lower().strip()=='link clicks']
    if len(keys)!=1:return None
    n=breakdown[keys[0]]
    return n if type(n) is int and 0<=n<=10**12 else None

def read_link_clicks(opener,post,receipt,token):
    if not website_only_message(post.get('message')):
        return None,'destination_not_verified'
    pid=receipt['provider_post_id']
    if post.get('id')!=pid or post.get('from',{}).get('id')!=PAGE_ID:
        return None,'identity_not_verified'
    url=f'https://graph.facebook.com/{META_API_VERSION}/{pid}/insights?'+urlencode({'metric':'post_clicks_by_type','period':'lifetime'})
    try:
        response=graph_get(opener,url=url,token=token,allowlist={url})
        value=link_click_count(response)
        if value is not None:return value,'available'
        # Meta sometimes returns an explicit empty lifetime breakdown when
        # the lifetime total is zero. Confirm the total independently for
        # the exact verified Page post. Never infer zero from an absent
        # bucket, malformed response, nonempty breakdown or positive total.
        if lifetime_insight_value(response,'post_clicks_by_type')=={}:
            total_url=f'https://graph.facebook.com/{META_API_VERSION}/{pid}/insights/post_clicks?period=lifetime'
            total=lifetime_insight_value(graph_get(opener,url=total_url,token=token,allowlist={total_url}),'post_clicks')
            if type(total) is int and total==0:return 0,'verified_zero_total_post_clicks'
        return None,'link_click_bucket_not_returned'
    except HTTPError as e:
        return None,'http_'+str(e.code)
    except (URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
        return None,'unavailable'


def reaction_breakdown(response):
    """Accept only an explicit lifetime post reaction-type count map."""
    rows=response.get('data') if isinstance(response,dict) else None
    if not isinstance(rows,list):return None
    matching=[r for r in rows if isinstance(r,dict) and r.get('name')=='post_reactions_by_type_total' and r.get('period')=='lifetime']
    if len(matching)!=1:return None
    values=matching[0].get('values')
    if not isinstance(values,list) or len(values)!=1 or not isinstance(values[0],dict):return None
    counts=values[0].get('value')
    allowed={'like','love','wow','haha','sorry','sad','anger','angry','care','thankful','pride','fire','hundred'}
    if not isinstance(counts,dict) or not counts:return None
    if any(not isinstance(k,str) or k.lower() not in allowed or type(v) is not int or not 0<=v<=10**12 for k,v in counts.items()):return None
    if len({k.lower() for k in counts})!=len(counts):return None
    total=sum(counts.values())
    return total if total<=10**12 else None


def _collect_post(opener, receipt, token, now):
    pid = receipt["provider_post_id"]
    url = f"https://graph.facebook.com/{META_API_VERSION}/{pid}?" + urlencode({"fields":POST_FIELDS})
    photo_id = None
    fallback = False
    try:
        post = graph_get(opener, url=url, token=token, allowlist={url})
    except (HTTPError, URLError, OSError, TimeoutError, ValueError,
            UnicodeError, json.JSONDecodeError, CollectorUnavailable):
        # Graph Page-post metrics may reject a photo-backed Page story.
        # The actual live publisher already proved that PHOTO readback works.
        try:
            photo, photo_id = _read_verified_photo(opener, receipt, token)
        except (HTTPError, URLError, OSError, TimeoutError, ValueError,
                UnicodeError, json.JSONDecodeError, CollectorUnavailable,
                ContractRejected):
            raise CollectorUnavailable("Meta photo and post readback unavailable; no analytics saved") from None
        fallback = True
        # Only construct the Page post identity from a verified photo story.
        post = {"id": photo["page_story_id"], "from": photo["from"]}
        # Verify the exact published caption, not the local copy.
        caption_url=f"https://graph.facebook.com/{META_API_VERSION}/{photo_id}?"+urlencode({"fields":"id,from{id},page_story_id,name"})
        try:
            caption_data=graph_get(opener,url=caption_url,token=token,allowlist={caption_url})
            if (caption_data.get("id")==photo_id and caption_data.get("page_story_id")==pid
                and caption_data.get("from",{}).get("id")==PAGE_ID and isinstance(caption_data.get("name"),str)):
                post["message"]=caption_data["name"]
        except (HTTPError,URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
            pass
    counts_target = photo_id if fallback else pid
    # Read only aggregate counts. An unsupported field must not suppress
    # independent measurements or be silently interpreted as zero.
    if post.get("id") != pid or post.get("from",{}).get("id") != PAGE_ID:
        raise CollectorUnavailable("Meta Page post identity mismatch")
    availability = {}
    for field in ("reactions", "comments", "shares"):
        status = "not_returned"
        def valid_count(obj):
            value = (obj.get("count") if field == "shares" else
                     obj.get("summary",{}).get("total_count") if isinstance(obj.get("summary"),dict) else None) if isinstance(obj,dict) else None
            return type(value) is int and 0 <= value <= 10**12
        if valid_count(post.get(field)):
            availability[field] = "available"
            continue
        # Explicit edge count is a supported alternative to field expansion.
        # No individual reactions, comments or user profiles are retained.
        if field != "shares":
            edge_url = (f"https://graph.facebook.com/{META_API_VERSION}/{counts_target}/{field}?"
                        + urlencode({"limit":0,"summary":"true" if field == "comments" else "total_count"}))
            try:
                counts = graph_get(opener,url=edge_url,token=token,allowlist={edge_url})
                if valid_count(counts):
                    post[field] = {"summary":{"total_count":counts["summary"]["total_count"]}}
                    availability[field] = "available"
                    continue
            except HTTPError as exc:
                status = "http_" + str(exc.code)
            except (URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
                status = "unavailable"
        expansion = field if field == "shares" else field+".limit(0).summary("+("total_count" if field=="reactions" else "true")+")"
        counts_url = (f"https://graph.facebook.com/{META_API_VERSION}/{counts_target}?"
                      + urlencode({"fields":"id,"+expansion}))
        try:
            counts = graph_get(opener,url=counts_url,token=token,allowlist={counts_url})
            if counts.get("id") == counts_target and valid_count(counts.get(field)):
                post[field] = counts[field]
                status = "available"
        except HTTPError as exc:
            status = "http_" + str(exc.code)
        except (URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
            status = "unavailable"
        availability[field] = status
    if availability.get("reactions")!="available":
        # The verified Page-story ID is the post insights identity even
        # when photo readback was needed to establish ownership.
        reaction_url=f"https://graph.facebook.com/{META_API_VERSION}/{pid}/insights?"+urlencode({"metric":"post_reactions_by_type_total","period":"lifetime"})
        try:
            value=reaction_breakdown(graph_get(opener,url=reaction_url,token=token,allowlist={reaction_url}))
            if value is not None:
                post["reactions"]={"summary":{"total_count":value}}
                availability["reactions"]="available"
            else:availability["reactions"]="breakdown_not_returned"
        except HTTPError as exc:
            availability["reactions"]="http_"+str(exc.code)
        except (URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
            availability["reactions"]="unavailable"
    # A photo-backed publication has two verified Graph identities. Try
    # the alternate aggregate edge only when the first identity omitted
    # a count. Do not sum both objects or fetch individual users/comments.
    missing=[field for field in ("reactions","comments") if availability.get(field)!="available"]
    if missing:
        alternate=pid if fallback else None
        if not fallback:
            try:
                _,alternate=_read_verified_photo(opener,receipt,token)
            except (HTTPError,URLError,OSError,TimeoutError,ValueError,CollectorUnavailable,ContractRejected):
                alternate=None
        if alternate and alternate!=counts_target:
            for field in missing:
                url=f"https://graph.facebook.com/{META_API_VERSION}/{alternate}/{field}?"+urlencode({"limit":0,"summary":"true" if field=="comments" else "total_count"})
                try:
                    value=graph_get(opener,url=url,token=token,allowlist={url}).get("summary")
                    n=value.get("total_count") if isinstance(value,dict) else None
                    if type(n) is int and 0<=n<=10**12:
                        post[field]={"summary":{"total_count":n}}
                        availability[field]="available"
                except (HTTPError,URLError,OSError,TimeoutError,ValueError,CollectorUnavailable):
                    pass
    insights = {"data": []}
    insights_target = photo_id if fallback else pid
    for metric, field in METRICS.items():
        insight_url = (f"https://graph.facebook.com/{META_API_VERSION}/{insights_target}/insights?"
                       + urlencode({"metric": metric}))
        try:
            result = graph_get(opener, url=insight_url, token=token, allowlist={insight_url})
            rows = result.get("data")
            if not isinstance(rows, list):
                raise CollectorUnavailable("invalid insights list")
            # Never let a failed optional metric discard a valid views result.
            matching = [r for r in rows if isinstance(r, dict) and r.get("name") == metric]
            insights["data"].extend(matching)
            availability[field] = "returned" if matching else "not_returned"
        except HTTPError as exc:
            availability[field] = "http_" + str(exc.code)
        except (URLError, OSError, TimeoutError, ValueError,
                UnicodeError, json.JSONDecodeError, CollectorUnavailable):
            availability[field] = "unavailable"
    try:
        snap = facebook_post_snapshot(post, receipt, collected_at=now, media_insights=insights)
        snap["metric_availability"] = {
            field: "available" if snap["metrics"][field] is not None else status
            for field, status in availability.items()
        }
        if snap["metrics"]["unique_viewers"]==0 and (snap["metrics"]["views"] or 0)>0:
            snap["metric_availability"]["unique_viewers"]="provider_zero_with_nonzero_views"
            # When the verified photo is the fallback identity, the actual
            # Page story can expose a valid count that the photo does not.
            if fallback:
                alt_url=f"https://graph.facebook.com/{META_API_VERSION}/{pid}/insights?"+urlencode({"metric":"post_total_media_view_unique"})
                try:
                    alternate=graph_get(opener,url=alt_url,token=token,allowlist={alt_url})
                    candidate=facebook_post_snapshot(post,receipt,collected_at=now,media_insights=alternate)["metrics"]["unique_viewers"]
                    if type(candidate) is int and 0<candidate<=snap["metrics"]["views"]:
                        snap["metrics"]["unique_viewers"]=candidate
                        snap["metric_availability"]["unique_viewers"]="verified_page_story_alternate"
                except (HTTPError,URLError,OSError,TimeoutError,ValueError,CollectorUnavailable,AnalyticsError):
                    pass
        if fallback:
            snap["source"] = "Meta Graph API v27.0 verified photo readback"
        value,status=read_link_clicks(opener,post,receipt,token)
        snap["metrics"]["link_clicks"]=value
        snap["metric_availability"]["link_clicks"]=status
        if value is not None:
            snap["link_click_scope"]=("Meta lifetime total post clicks explicitly zero; empty breakdown; verified single-CoinoSwap-link message; not landing-page visits" if status=="verified_zero_total_post_clicks" else "Meta lifetime link clicks on a verified single-CoinoSwap-link message; not landing-page visits")
    except AnalyticsError:
        raise CollectorUnavailable("provider metrics failed provenance validation") from None
    return snap


def collect(*, token: str, now: datetime, root: Path = RECEIPT_DIR,
            output: Path = OUTPUT_DIR, opener=None, max_age_days=MAX_AGE_DAYS) -> dict:
    if not _safe_token(token):
        raise CollectorUnavailable("Meta analytics token unavailable or invalid",reason="token_invalid")
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise CollectorUnavailable("collection requires a timezone-aware clock")
    now = now.astimezone(SAST)
    if opener is None:
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()),
                              _RejectRedirects())
    try:
        meta = graph_get(opener, url=GRAPH_ME_URL, token=token, allowlist={GRAPH_ME_URL})
        confirm_page_token_identity(meta)
    except HTTPError as exc:
        # Numeric HTTP status only; never emit provider bodies or token-bearing URLs.
        raise CollectorUnavailable("CoinoSwap Meta Page authentication failed (HTTP " + str(exc.code) + ")",reason="auth_http_"+str(exc.code)) from None
    except (URLError, OSError, TimeoutError, ValueError, TypeError,
            ContractRejected, UnicodeError, json.JSONDecodeError):
        raise CollectorUnavailable("CoinoSwap Meta Page authentication failed (network or response)",reason="auth_network_or_identity") from None
    sources = receipt_sources(root)
    if not any(directory.is_dir() for _, directory in sources):
        return {"status":"NO_VERIFIED_RECEIPTS","snapshots_created":0,"posts_eligible":0}
    try:
        receipts = load_receipts(sources)
        # The active Page token cannot read the retired Page. Existing receipts
        # and snapshots from that Page stay available to the dashboard archive.
        receipts = [r for r in receipts if r.get("page_id") == PAGE_ID]
    except ReceiptError as exc:
        raise CollectorUnavailable(str(exc),reason='receipt_validation') from exc
    prepared = []
    unavailable = []
    eligible_count = 0
    skipped_existing = 0
    skipped_outside_window = 0
    for receipt in receipts:
        day = datetime.strptime(receipt['date_sast'], '%Y-%m-%d').date()
        if day > now.date() or (now.date() - day).days > max_age_days:
            skipped_outside_window += 1
            continue
        eligible_count += 1
        folder = output if receipt['campaign_key'] == 'daily_rates' else output / receipt['campaign_key'] / receipt['provider_post_id']
        destination = folder / receipt["date_sast"] / (snapshot_filename(now) if max_age_days == MAX_AGE_DAYS else now.strftime("%Y-%m-%dT%H%M%S") + "-heartbeat.json")
        if destination.exists():
            # A day's snapshot is immutable; re-running must never change it.
            skipped_existing += 1
            continue
        try:
            snap = _collect_post(opener, receipt, token, now)
        except CollectorUnavailable as exc:
            unavailable.append({'provider_post_id': receipt['provider_post_id'], 'reason': str(exc)})
            continue
        prepared.append((destination, snap))
    # Each saved snapshot has passed receipt and Meta identity checks.
    for dest, snapshot in prepared:
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            with dest.open("x", encoding="utf-8") as handle:
                json.dump(snapshot, handle, ensure_ascii=False, sort_keys=True, indent=2)
                handle.write("\n")
        except FileExistsError:
            # Concurrent identical-time collection must not fail the entire batch.
            skipped_existing += 1
            continue
    if unavailable and not prepared and not skipped_existing:
        raise CollectorUnavailable('Meta analytics unavailable for all eligible posts',reason='all_posts_unavailable')
    return {"status":"PARTIAL_COLLECTION" if unavailable else "COLLECTED",
            "unavailable_posts":unavailable,"snapshots_created":len(prepared),
            "posts_eligible":eligible_count,
            "snapshots_already_present":skipped_existing,
            "receipts_outside_collection_window":skipped_outside_window,
            "collection_window_days":MAX_AGE_DAYS}


def main() -> int:
    try:
        result = collect(token=os.getenv(TOKEN_ENV,""), now=datetime.now(SAST))
        print(json.dumps(result, sort_keys=True))
        return 2 if result['status'] == 'PARTIAL_COLLECTION' else 0
    except CollectorUnavailable as exc:
        # Never print a raw provider error, response body, or API credentials.
        print(json.dumps({"status":"COLLECTION_BLOCKED","reason":str(exc),
                          "social_posts_created":0}),file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
