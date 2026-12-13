import calendar
from datetime import datetime, timezone

import feedparser
from database import is_seen, mark_as_seen

# Dictionary of RSS sources: Name -> (URL, kind)
RSS_SOURCES = {
    "WordPress Core Releases": ("https://wordpress.org/news/category/releases/feed/", "changelog"),
    "WP Rocket Blog": ("https://wp-rocket.me/blog/feed/", "blog"),
    "FlyingPress Blog": ("https://flyingpress.com/blog/feed/", "blog"),
    "LiteSpeed Cache Blog": ("https://blog.litespeedtech.com/feed/", "blog"),
    "Perfmatters Blog": ("https://perfmatters.io/blog/feed/", "blog"),
    "W3 Total Cache GitHub": ("https://github.com/BoldGrid/w3-total-cache/releases.atom", "release"),
}


def _published(entry):
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return datetime.fromtimestamp(calendar.timegm(t), timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    return None


def check_rss_feeds():
    new_items = []
    for source_name, (url, kind) in RSS_SOURCES.items():
        try:
            feed = feedparser.parse(url, agent="Mozilla/5.0 (compatible; OptiwaveTracker/1.0)")
            limit = 10 if source_name.startswith("WordPress") else 5
            for entry in feed.entries[:limit]:  # Check the latest entries
                item_id = entry.get("id") or entry.link
                item = {"source": source_name, "title": entry.title, "link": entry.link,
                        "kind": kind, "published_at": _published(entry)}
                if not is_seen(item_id):
                    new_items.append(item)
                mark_as_seen(item_id, source_name, item["title"], item["link"], kind, item["published_at"])
        except Exception as e:
            print(f"Error fetching {source_name}: {e}")

    return new_items
