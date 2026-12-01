"""Resolve a held coin using immutable source, reservations and read-only Meta evidence."""
import json
import os
import subprocess
from datetime import datetime
from urllib.parse import urlencode, urlsplit, parse_qsl, urlunsplit
from urllib.request import build_opener, HTTPSHandler, ProxyHandler
import ssl
import why_swap as why


def git(*args):
    return subprocess.check_output(["git", *args], text=True, timeout=20).strip()


def find_publication(feed, caption, day):
    if not isinstance(feed.get("data"), list) or (feed.get("paging") or {}).get("next"):
        raise why.Block("incomplete reconciliation feed; inspect original attempt")
    posts = [p for p in feed["data"] if p.get("message") == caption]
    if len(posts) != 1:
        raise why.Block("reserved coin has no unique caption match; inspect original run and Page before any resend")
    post = posts[0]
    stamp = datetime.fromisoformat(post["created_time"].replace("Z", "+00:00"))
    attachments = post.get("attachments", {}).get("data", [])
    if (stamp.utcoffset() is None or stamp.astimezone(why.SAST).date().isoformat() != day
            or len(attachments) != 1 or attachments[0].get("type") != "photo"):
        raise why.Block("ambiguous original photo; reconcile manually")
    return post["id"], attachments[0]["target"]["id"], stamp.astimezone(why.SAST)


def reconcile(root, today):
    index = why.next_coin(root, today)
    if index is None:
        return False
    key = why.coin_key(index)
    prefix = "coinoswap-facebook-why-swap-coin-" + key
    for tag in git("tag", "--list", prefix + "*").splitlines():
        sha = git("rev-parse", tag + "^{commit}")
        # A no-send marker is valid only for this exact reservation and commit.
        marker = "coinoswap-why-swap-unsent-" + tag
        if git("tag", "--list", marker) and git("rev-parse", marker+"^{commit}") == sha:
            continue
        days = git("tag", "--list", "coinoswap-facebook-why-swap-day-*", "--points-at", sha).splitlines()
        if len(days) != 1:
            raise why.Block("ambiguous day reservation for " + key)
        day_tag = days[0]
        day = day_tag[-10:]
        if datetime.fromisoformat(day).date().isoformat() != day or day > today:
            raise why.Block("invalid reserved day")
        file = str(root / "assets" / (day + "-" + key))
        data = json.loads(git("show", sha + ":" + file + ".json"))
        png = subprocess.check_output(["git","show",sha + ":" + file + ".png"],timeout=20)
        digest = why.checked_asset(data,png,index,day,root=root)
        token = os.environ["COINOSWAP_FB_PAGE_ACCESS_TOKEN"]
        opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context()), why._RejectRedirects())
        def get(url):
            return why._get_json(opener,url,token,allowed={url})
        why.confirm_page_token_identity(get(why.GRAPH_ME_URL))
        parts = urlsplit(why.published_posts_date_scoped_url(day))
        query = dict(parse_qsl(parts.query))
        query["fields"] = "id,message,created_time,attachments{type,target}"
        feed = get(urlunsplit(parts._replace(query=urlencode(query))))
        post_id, photo_id, stamp = find_publication(feed,data["caption"],day)
        spec = why.facebook_verify_spec(photo_id)
        confirmed = why.verify_facebook_photo(photo_id,get(spec.url+"?"+urlencode(spec.body)),expected_post_id=post_id)
        record = dict(status="PUBLISHED",verification="META_PAGE_PHOTO_READBACK",page_id=why.COINOSWAP_PAGE_ID,
                      coin_key=key,date_sast=day,published_at_sast=stamp.isoformat(),mode=data.get("mode","UNCLASSIFIED"),
                      target_sast=data.get("target_sast"),provider_post_id=confirmed.provider_post_id,
                      public_url=confirmed.public_url,source_commit=sha,source_image_sha256=digest,brand=data["brand"],
                      day_reservation=day_tag,coin_reservation=tag,reconciled_by_run=os.environ.get("GITHUB_RUN_ID"))
        with (root/"facebook-publications"/(key+".json")).open("x") as f:
            json.dump(record,f,indent=2)
        return True
    return False


if __name__ == "__main__":
    reconcile(why.ROOT,datetime.now(why.SAST).date().isoformat())
