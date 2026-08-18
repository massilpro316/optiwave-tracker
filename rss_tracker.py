import feedparser
from database import is_seen, mark_as_seen

# Dictionary of RSS sources: Name -> URL
RSS_SOURCES = {
    "WP Rocket Blog": "https://wp-rocket.me/blog/feed/",
    "NitroPack WP Repo": "https://wordpress.org/plugins/nitropack/feed/",
    "FlyingPress Blog": "https://flyingpress.com/blog/feed/",
    "LiteSpeed Cache Blog": "https://blog.litespeedtech.com/feed/",
    "Perfmatters Blog": "https://perfmatters.io/blog/feed/",
    "W3 Total Cache GitHub": "https://github.com/BoldGrid/w3-total-cache/releases.atom",
    "WP Fastest Cache": "https://wordpress.org/plugins/wp-fastest-cache/feed/",
    "SiteGround Optimizer": "https://wordpress.org/plugins/sg-cachepress/feed/"
}

def check_rss_feeds():
    new_items = []
    for source_name, url in RSS_SOURCES.items():
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:5]: # Check the 5 latest entries
                item_id = entry.id if hasattr(entry, 'id') else entry.link
                if not is_seen(item_id):
                    title = entry.title
                    link = entry.link
                    new_items.append({
                        "source": source_name,
                        "title": title,
                        "link": link
                    })
                    mark_as_seen(item_id, source_name, title)
        except Exception as e:
            print(f"Error fetching {source_name}: {e}")
            
    return new_items
