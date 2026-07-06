"""RSS pollers. Returns only NEW items (unseen URLs); marks everything seen."""

import logging
from datetime import datetime

import feedparser

import db

log = logging.getLogger("news")


def keyword_match(title: str, keywords: list[str]) -> bool:
    t = title.lower()
    return any(k.lower() in t for k in keywords)


def poll_feeds(conn, feeds: list[str], keywords: list[str]) -> list[dict]:
    """Fetch all feeds; return new, keyword-matched headlines.

    Non-matching new items are marked seen and discarded (no API call ever).
    """
    now = datetime.now().isoformat(timespec="seconds")
    matched = []
    for feed_url in feeds:
        try:
            parsed = feedparser.parse(feed_url)
        except Exception as e:
            log.warning("RSS feed %s failed: %s", feed_url, e)
            continue
        for entry in parsed.get("entries", []):
            url = entry.get("link")
            title = (entry.get("title") or "").strip()
            if not url or not title or db.news_is_seen(conn, url):
                continue
            hit = keyword_match(title, keywords)
            db.mark_news_seen(conn, url, title, feed_url, entry.get("published", ""), hit, now)
            if hit:
                matched.append({"title": title, "url": url, "source": feed_url})
    return matched
