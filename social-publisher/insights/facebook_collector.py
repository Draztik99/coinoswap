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
POST_FIELDS = "id,from{id},created_time,permalink_url,reactions.limit(0).summary(true),comments.limit(0).summary(true),shares"
METRIC = "post_media_view"
MAX_AGE_DAYS = 32


def snapshot_filename(now: datetime) -> str:
    """Two immutable SAST observation windows per day, not fake zero values.

    The morning/afternoon snapshot and evening follow-up have different paths.
    A delayed retry within the SAME window is a no-op. Historical daily
    YYYY-MM-DD.json snapshots remain valid and are never overwritten.
    """
    now = now.astimezone(SAST)
    bucket = "early" if now.hour < 18 else "evening"
    return now.date().isoformat() + "-" + bucket + ".json"


class CollectorUnavailable(RuntimeError):
    pass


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


def _collect_post(opener, receipt, token, now):
    pid = receipt["provider_post_id"]
    url = f"https://graph.facebook.com/{META_API_VERSION}/{pid}?" + urlencode({"fields":POST_FIELDS})
    insight_url = f"https://graph.facebook.com/{META_API_VERSION}/{pid}/insights?" + urlencode({"metric":METRIC})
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
        count_fields = "id,reactions.limit(0).summary(true),comments.limit(0).summary(true),shares"
        counts_url = (f"https://graph.facebook.com/{META_API_VERSION}/{photo_id}?"
                      + urlencode({"fields":count_fields}))
        try:
            counts = graph_get(opener, url=counts_url, token=token, allowlist={counts_url})
            if counts.get("id") == photo_id:
                post.update({key:counts[key] for key in ("reactions", "comments", "shares")
                             if key in counts})
        except (HTTPError, URLError, OSError, TimeoutError, ValueError,
                UnicodeError, json.JSONDecodeError, CollectorUnavailable):
            # Unknown counts intentionally remain NULL, never zero.
            pass
    insights = None
    insights_target = photo_id if fallback else pid
    insight_url = (f"https://graph.facebook.com/{META_API_VERSION}/{insights_target}/insights?"
                   + urlencode({"metric":METRIC}))
    try:
        insights = graph_get(opener, url=insight_url, token=token, allowlist={insight_url})
    except (HTTPError, URLError, OSError, TimeoutError, ValueError,
            UnicodeError, json.JSONDecodeError, CollectorUnavailable):
        # Optional metric may be deprecated or denied; leave views=N/A.
        pass
    try:
        snap = facebook_post_snapshot(post, receipt, collected_at=now, media_insights=insights)
        if fallback:
            snap["source"] = "Meta Graph API v27.0 verified photo readback"
    except AnalyticsError:
        raise CollectorUnavailable("provider metrics failed provenance validation") from None
    return snap


def collect(*, token: str, now: datetime, root: Path = RECEIPT_DIR,
            output: Path = OUTPUT_DIR, opener=None) -> dict:
    if not _safe_token(token):
        raise CollectorUnavailable("Meta analytics token unavailable or invalid")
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
        raise CollectorUnavailable("CoinoSwap Meta Page authentication failed (HTTP " + str(exc.code) + ")") from None
    except (URLError, OSError, TimeoutError, ValueError, TypeError,
            ContractRejected, UnicodeError, json.JSONDecodeError):
        raise CollectorUnavailable("CoinoSwap Meta Page authentication failed (network or response)") from None
    sources = receipt_sources(root)
    if not any(directory.is_dir() for _, directory in sources):
        return {"status":"NO_VERIFIED_RECEIPTS","snapshots_created":0,"posts_eligible":0}
    try:
        receipts = load_receipts(sources)
    except ReceiptError as exc:
        raise CollectorUnavailable(str(exc)) from exc
    prepared = []
    unavailable = []
    eligible_count = 0
    skipped_existing = 0
    skipped_outside_window = 0
    for receipt in receipts:
        day = datetime.strptime(receipt['date_sast'], '%Y-%m-%d').date()
        if day > now.date() or (now.date() - day).days > MAX_AGE_DAYS:
            skipped_outside_window += 1
            continue
        eligible_count += 1
        folder = output if receipt['campaign_key'] == 'daily_rates' else output / receipt['campaign_key'] / receipt['provider_post_id']
        destination = folder / receipt["date_sast"] / snapshot_filename(now)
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
            raise CollectorUnavailable("immutable daily analytics snapshot already exists") from None
    if unavailable and not prepared and not skipped_existing:
        raise CollectorUnavailable('Meta analytics unavailable for all eligible posts')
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
