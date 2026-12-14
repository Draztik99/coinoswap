"""Read-only reconciliation against CoinoSwap's public Telegram channel preview."""
from __future__ import annotations

from datetime import datetime, date
from html.parser import HTMLParser
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo
import re
import time

SAST = ZoneInfo("Africa/Johannesburg")
CHANNEL = "coinoswap"
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
             "meta", "param", "source", "track", "wbr"}


class PublicChannelUnavailable(RuntimeError):
    pass


class _PreviewParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.posts = []
        self.current = None
        self.text_depth = 0

    def _finish(self):
        if self.current is not None:
            self.current["text"] = " ".join(" ".join(self.current.pop("text_parts")).split())
            self.posts.append(self.current)
            self.current = None
        self.text_depth = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        post_ref = attrs.get("data-post", "")
        if tag == "div" and post_ref.startswith(CHANNEL + "/"):
            self._finish()
            match = re.fullmatch(re.escape(CHANNEL) + r"/([0-9]+)", post_ref)
            if match:
                self.current = {
                    "message_id": int(match.group(1)),
                    "datetime": None,
                    "text_parts": [],
                    "text": "",
                    "has_photo": False,
                }

        if self.current is None:
            return

        classes = set(attrs.get("class", "").split())
        if tag == "time" and attrs.get("datetime"):
            self.current["datetime"] = attrs["datetime"]
        if classes.intersection({"tgme_widget_message_photo_wrap", "tgme_widget_message_photo"}):
            self.current["has_photo"] = True
        if tag == "div" and "tgme_widget_message_text" in classes:
            self.text_depth = 1
        elif self.text_depth and tag not in VOID_TAGS:
            self.text_depth += 1

    def handle_endtag(self, tag):
        if self.text_depth and tag not in VOID_TAGS:
            self.text_depth -= 1
            if self.text_depth <= 0:
                self.text_depth = 0

    def handle_data(self, data):
        if self.current is not None and self.text_depth:
            self.current["text_parts"].append(data)

    def close(self):
        super().close()
        self._finish()


def parse_channel_html(document: str, day: str):
    """Return the matching Daily Prices post, or None only when the page proves absence."""
    try:
        target_day = date.fromisoformat(day)
        if target_day.isoformat() != day:
            raise ValueError()
    except (TypeError, ValueError):
        raise PublicChannelUnavailable("invalid SAST date for Telegram readback") from None

    parser = _PreviewParser()
    try:
        parser.feed(document)
        parser.close()
    except Exception:
        raise PublicChannelUnavailable("Telegram public-channel page could not be parsed") from None

    if not parser.posts:
        raise PublicChannelUnavailable("Telegram public-channel page contained no verifiable posts")

    dated = []
    for post in parser.posts:
        try:
            stamp = datetime.fromisoformat(post["datetime"])
            if stamp.utcoffset() is None:
                continue
            stamp = stamp.astimezone(SAST)
        except (TypeError, ValueError):
            continue
        post["published_at_sast"] = stamp.isoformat()
        post["date_sast"] = stamp.date().isoformat()
        dated.append(post)

    if not dated:
        raise PublicChannelUnavailable("Telegram public-channel page contained no verifiable timestamps")

    day_label = f"Your {target_day.day} {target_day.strftime('%B')} crypto market check".casefold()
    matches = [p for p in dated if day_label in p["text"].casefold()]
    if matches:
        match = max(matches, key=lambda p: p["message_id"])
        if not match["has_photo"]:
            raise PublicChannelUnavailable("Today's Daily Prices caption exists but its photo cannot be verified; no resend")
        return match

    newest = max(dated, key=lambda p: p["message_id"])
    if newest["date_sast"] > day:
        raise PublicChannelUnavailable("Telegram preview is ahead of the requested SAST date")
    oldest = min(dated, key=lambda p: p["message_id"])
    if len(dated) >= 20 and oldest["date_sast"] == day:
        raise PublicChannelUnavailable("Telegram preview may be truncated within today's posts; no resend")
    return None


def read_daily_post(day: str):
    """Fetch a cache-busted public channel preview; fail closed on any ambiguity."""
    url = f"https://t.me/s/{CHANNEL}?coinoswap_readback={int(time.time())}"
    request = Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; CoinoSwapPublisher/1.0)",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })
    try:
        with urlopen(request, timeout=18) as response:
            if getattr(response, "status", 200) != 200:
                raise PublicChannelUnavailable("Telegram public-channel readback returned a non-200 status")
            document = response.read(2_000_000).decode("utf-8", "replace")
    except HTTPError as exc:
        raise PublicChannelUnavailable(f"Telegram public-channel readback HTTP {exc.code}") from None
    except URLError as exc:
        reason = type(exc.reason).__name__
        raise PublicChannelUnavailable(f"Telegram public-channel readback transport error ({reason})") from None
    except TimeoutError:
        raise PublicChannelUnavailable("Telegram public-channel readback timed out") from None
    except PublicChannelUnavailable:
        raise
    except Exception as exc:
        raise PublicChannelUnavailable(f"Telegram public-channel readback failed ({type(exc).__name__})") from None

    if "coinoswap" not in document.casefold():
        raise PublicChannelUnavailable("Telegram preview did not identify the expected public channel")
    try:
        return parse_channel_html(document, day)
    except PublicChannelUnavailable as exc:
        raise PublicChannelUnavailable(str(exc)) from None
