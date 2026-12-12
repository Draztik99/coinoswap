"""CoinoSwap Social Analytics v1: strict, provenance-first post records.

Pure data transformation. No provider requests and no publication actions.
Zero is a measured zero, None is unavailable, never interchangeable.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from post_catalog import campaign_key, post_name, PAGE_IDS

SAST = ZoneInfo("Africa/Johannesburg")
PAGE_ID = "1585634904622925"
FIELDS = ("reach","unique_viewers","views","reactions","likes","comments","shares","saves","interactions","link_clicks")


class AnalyticsError(ValueError):
    pass


def count(value, name: str):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AnalyticsError("invalid measured " + name)
    return value


def stamp(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise AnalyticsError("timezone-aware collection time required")
    return value.astimezone(SAST).isoformat(timespec="seconds")


def safe_url(value: str, hosts: set[str]) -> str:
    if not isinstance(value, str):
        raise AnalyticsError("missing post URL")
    p = urlsplit(value)
    if (p.scheme != "https" or p.hostname not in hosts or p.username or p.password
            or p.fragment or not p.path.strip("/") or p.port is not None):
        raise AnalyticsError("invalid post URL")
    if any(x in p.query.lower() for x in ("access_token=", "token=", "api_key=", "secret=")):
        raise AnalyticsError("credential-bearing post URL")
    return value


def meta_count(container, label):
    """An omitted Graph summary is unavailable, not zero."""
    if not isinstance(container, dict) or not isinstance(container.get("summary"), dict):
        return None
    return count(container["summary"].get("total_count"), label)


def metric_values() -> dict:
    return {field: None for field in FIELDS}


def facebook_post_snapshot(post: dict, receipt: dict, *, collected_at: datetime,
                           media_insights: dict | None = None) -> dict:
    if not isinstance(post, dict) or not isinstance(receipt, dict):
        raise AnalyticsError("missing Meta post or verified receipt")
    if receipt.get("platform") != "facebook" or receipt.get("status") != "PUBLISHED":
        raise AnalyticsError("not a verified Facebook publication")
    receipt = {"campaign_key": "daily_rates", **receipt}
    pid = receipt.get("provider_post_id")
    page_id = receipt.get("page_id", PAGE_ID)
    if (not isinstance(page_id, str) or page_id not in PAGE_IDS
            or not isinstance(pid, str) or not pid.startswith(page_id + "_")
            or not pid[len(page_id)+1:].isdigit()):
        raise AnalyticsError("invalid CoinoSwap Page post ID")
    if post.get("id") != pid or not isinstance(post.get("from"), dict) or post["from"].get("id") != page_id:
        raise AnalyticsError("Graph readback does not belong to CoinoSwap")
    date_sast = receipt.get("date_sast")
    if not isinstance(date_sast, str) or len(date_sast) != 10:
        raise AnalyticsError("receipt missing SAST publication date")
    published_at = receipt.get("published_at_sast")
    try:
        published = datetime.fromisoformat(published_at).astimezone(SAST)
    except (ValueError, TypeError, AttributeError) as exc:
        raise AnalyticsError("invalid verified publication time") from exc
    if published.date().isoformat() != date_sast:
        raise AnalyticsError("receipt date mismatch")
    url = safe_url(receipt.get("public_url"), {"facebook.com", "www.facebook.com", "m.facebook.com"})
    metrics = metric_values()
    metrics["reactions"] = meta_count(post.get("reactions"), "reactions")
    metrics["comments"] = meta_count(post.get("comments"), "comments")
    shares = post.get("shares")
    if isinstance(shares, dict):
        metrics["shares"] = count(shares.get("count"), "shares")
    if all(metrics[name] is not None for name in ("reactions", "comments", "shares")):
        metrics["interactions"] = sum(metrics[name] for name in ("reactions", "comments", "shares"))
    if media_insights is not None:
        if not isinstance(media_insights, dict) or not isinstance(media_insights.get("data"), list):
            raise AnalyticsError("invalid Meta Insights response")
        for item in media_insights["data"]:
            if not isinstance(item, dict) or item.get("name") not in {
                "post_media_view", "post_total_media_view_unique"
            }:
                continue
            values = item.get("values")
            if isinstance(values, list) and values and isinstance(values[0], dict):
                field = "views" if item["name"] == "post_media_view" else "unique_viewers"
                metrics[field] = count(values[0].get("value"), field)
    return {
        "schema_version": 1, "platform": "facebook",
        "campaign_key": campaign_key(receipt), "post_name": post_name(receipt),
        "provider_post_id": pid, "date_sast": date_sast,
        "published_at_sast": published.isoformat(timespec="seconds"),
        "collected_at_sast": stamp(collected_at), "public_url": url,
        "source": "Meta Graph API v27.0 read-only post",
        "source_receipt": receipt.get("source_receipt", "docs/daily-rates/facebook-publications/" + date_sast + ".json"),
        "metrics": metrics,
        "metric_status": "partial" if any(value is None for value in metrics.values()) else "complete",
    }

