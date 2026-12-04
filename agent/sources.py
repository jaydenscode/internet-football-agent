"""Collects today's NFL + college football headlines from public RSS feeds.

A story that many different outlets are covering at once is a good sign it's
going viral, so we group near-duplicate headlines and count distinct outlets.
Claude then uses web search to dig into whichever stories look hottest.
"""
import calendar
import re
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Dict, List

import feedparser
import requests

UA = "Mozilla/5.0 (compatible; football-page-content-bot/1.0)"

FEEDS = {
    # Google News aggregates hundreds of outlets, great signal for "what's everyone covering"
    "gn_nfl": "https://news.google.com/rss/search?q=NFL+when:1d&hl=en-US&gl=US&ceid=US:en",
    "gn_cfb": "https://news.google.com/rss/search?q=%22college+football%22+when:1d&hl=en-US&gl=US&ceid=US:en",
    "gn_viral": "https://news.google.com/rss/search?q=(NFL+OR+%22college+football%22)+(viral+OR+reacts+OR+fans+OR+trending)+when:1d&hl=en-US&gl=US&ceid=US:en",
    "espn_nfl": "https://www.espn.com/espn/rss/nfl/news",
    "espn_cfb": "https://www.espn.com/espn/rss/ncf/news",
    "cbs_nfl": "https://www.cbssports.com/rss/headlines/nfl/",
    "cbs_cfb": "https://www.cbssports.com/rss/headlines/college-football/",
}

SPAM = re.compile(r"promo code|invite code|bonus code|sign-?up bonus|\$\d+ bonus|betting promo", re.I)

STOP = set("""a an the and or of to in on for with at by from is are was were be been his her their
its it this that as after before into over vs vs. new says said report reports per nfl college football
week game games season will can could would should not no up out about how why what who""".split())


def _keywords(title: str) -> set:
    words = re.findall(r"[A-Za-z][A-Za-z'.-]+", title.lower())
    return {w.strip(".'") for w in words if w not in STOP and len(w) > 2}


def _clean_title(title: str, source: str) -> str:
    # Google News titles end with " - Outlet Name"
    if source.startswith("gn_") and " - " in title:
        title = title.rsplit(" - ", 1)[0]
    return title.strip()


def fetch_headlines(max_age_hours: float = 30) -> List[Dict]:
    items = []
    now = time.time()
    for key, url in FEEDS.items():
        try:
            resp = requests.get(url, headers={"User-Agent": UA}, timeout=15)
            resp.raise_for_status()
            feed = feedparser.parse(resp.content)
        except Exception as e:  # one dead feed should never stop the run
            print(f"[sources] {key} failed: {e}")
            continue
        for entry in feed.entries[:60]:
            ts = entry.get("published_parsed") or entry.get("updated_parsed")
            published = calendar.timegm(ts) if ts else now  # feed times are UTC
            if now - published > max_age_hours * 3600:
                continue
            if SPAM.search(entry.title):
                continue
            outlet = key
            if key.startswith("gn_"):
                src = entry.get("source")
                outlet = (src.get("title") if isinstance(src, dict) else None) or entry.title.rsplit(" - ", 1)[-1]
            items.append({
                "title": _clean_title(entry.title, key),
                "outlet": outlet,
                "feed": key,
                "link": entry.get("link", ""),
                "hours_ago": round((now - published) / 3600, 1),
            })
    return items


def cluster_stories(items: List[Dict], top_n: int = 25) -> List[Dict]:
    """Group headlines about the same story; rank by how many outlets cover it + recency."""
    clusters: List[Dict] = []
    for it in items:
        kw = _keywords(it["title"])
        if not kw:
            continue
        best, best_overlap = None, 0.0
        for c in clusters:
            overlap = len(kw & c["kw"]) / max(1, min(len(kw), len(c["kw"])))
            if overlap > best_overlap:
                best, best_overlap = c, overlap
        if best is not None and best_overlap >= 0.5:
            best["items"].append(it)
            best["kw"] |= kw
        else:
            clusters.append({"kw": set(kw), "items": [it]})

    ranked = []
    for c in clusters:
        outlets = {i["outlet"] for i in c["items"]}
        freshest = min(i["hours_ago"] for i in c["items"])
        viral_feed_hit = any(i["feed"] == "gn_viral" for i in c["items"])
        score = len(outlets) * 2 + (3 if viral_feed_hit else 0) + max(0, 12 - freshest) / 4
        ranked.append({
            "headline": c["items"][0]["title"],
            "other_headlines": list({i["title"] for i in c["items"][1:6]}),
            "outlet_count": len(outlets),
            "freshest_hours_ago": freshest,
            "buzz_score": round(score, 1),
            "link": c["items"][0]["link"],
        })
    ranked.sort(key=lambda r: r["buzz_score"], reverse=True)
    return ranked[:top_n]


def trending_stories() -> List[Dict]:
    return cluster_stories(fetch_headlines())


if __name__ == "__main__":
    for s in trending_stories():
        print(f"{s['buzz_score']:>5}  ({s['outlet_count']} outlets, {s['freshest_hours_ago']}h)  {s['headline']}")
