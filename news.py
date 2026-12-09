"""Collect recent AI headlines from free RSS feeds (no paid web search)."""
import calendar
import html
import re
import time

import feedparser
import requests

FEEDS = [
    "https://www.technologyreview.com/topic/artificial-intelligence/feed",
    "https://arstechnica.com/ai/feed/",
    "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
    "https://techcrunch.com/category/artificial-intelligence/feed/",
    "https://www.sciencedaily.com/rss/computers_math/artificial_intelligence.xml",
    "https://www.geektime.co.il/feed/",
]
MAX_AGE_HOURS = 48
MAX_ITEMS = 25
UA = {"User-Agent": "Mozilla/5.0 (compatible; ai-ivrit-bot/1.0; +https://t.me/ai_ivrit)"}


def _clean(text: str, limit: int = 300) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()[:limit]


def fetch_headlines(seen_urls: set[str]) -> list[dict]:
    """Return recent, unseen items: title, summary, url, source. Failing feeds are skipped."""
    cutoff = time.time() - MAX_AGE_HOURS * 3600
    items = []
    for url in FEEDS:
        try:
            resp = requests.get(url, headers=UA, timeout=20)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as exc:  # noqa: BLE001
            print(f"Feed failed: {url}: {exc}")
            continue
        source = feed.feed.get("title", url)
        for e in feed.entries:
            ts = e.get("published_parsed") or e.get("updated_parsed")
            if ts and calendar.timegm(ts) < cutoff:
                continue
            link = e.get("link", "")
            if not link or link in seen_urls:
                continue
            items.append({
                "title": _clean(e.get("title", ""), 200),
                "summary": _clean(e.get("summary", "")),
                "url": link,
                "source": _clean(source, 60),
                "ts": calendar.timegm(ts) if ts else 0,
            })
    items.sort(key=lambda i: i["ts"], reverse=True)
    return items[:MAX_ITEMS]


ARTICLE_LIMIT = 8000


def fetch_article(url: str) -> str:
    """Return the main text of an article, or "" if it can't be fetched."""
    try:
        import trafilatura
        resp = requests.get(url, headers=UA, timeout=25)
        resp.raise_for_status()
        text = trafilatura.extract(resp.text, include_comments=False, include_tables=False) or ""
        return text.strip()[:ARTICLE_LIMIT]
    except Exception as exc:  # noqa: BLE001
        print(f"Article fetch failed: {url}: {exc}")
        return ""
