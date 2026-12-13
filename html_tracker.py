import re
from datetime import datetime

import requests
from bs4 import BeautifulSoup
from database import is_seen, mark_as_seen

HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                         '(KHTML, like Gecko) Chrome/120.0 Safari/537.36'}
VERSION_RE = re.compile(r'^(?:Version\s+)?v?(\d+(?:\.\d+)+)')
ENTRIES_PER_SOURCE = 5


def parse_date(text, formats):
    """Find a date in free text such as '3.24 October 27th, 2026' or '2.7.3 – 12.09.2026'."""
    text = re.sub(r'(\d)(st|nd|rd|th)\b', r'\1', text)
    candidates = re.findall(r'[A-Za-z]+\.? \d{1,2},? \d{4}|\d{1,2} [A-Za-z]+,? \d{4}|'
                            r'\d{4}-\d{2}-\d{2}|\d{1,2}[./]\d{1,2}[./]\d{4}', text)
    for c in candidates:
        c = c.replace(',', '')
        for fmt in formats:
            try:
                return datetime.strptime(c, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    return None


# name, url, id prefix, heading selector, date formats
CHANGELOGS = [
    ("FlyingPress Changelog", "https://flyingpress.com/changelog/", "flyingpress_changelog_",
     "article h4.wp-block-heading", ["%d %B %Y"]),
    ("WP Rocket Changelog", "https://wp-rocket.me/changelog/", "wprocket_changelog_",
     "h3.wp-block-post-title", ["%B %d %Y"]),
    ("Perfmatters Changelog", "https://perfmatters.io/changelog/", "perfmatters_changelog_",
     ".hkb-article__content h2", ["%m.%d.%Y"]),
]

# Plugins tracked through the WordPress.org plugin API (their old RSS feeds were removed).
WP_PLUGINS = {
    "NitroPack": "nitropack",
    "WP Fastest Cache": "wp-fastest-cache",
    "SiteGround Optimizer": "sg-cachepress",
    "LiteSpeed Cache": "litespeed-cache",
}


def _record(new_items, item_id, source, title, link, kind, published_at):
    if not is_seen(item_id):
        new_items.append({"source": source, "title": title, "link": link,
                          "kind": kind, "published_at": published_at})
    mark_as_seen(item_id, source, title, link, kind, published_at)


def check_changelogs(new_items):
    for name, url, prefix, selector, formats in CHANGELOGS:
        try:
            res = requests.get(url, headers=HEADERS, timeout=15)
            res.raise_for_status()
            soup = BeautifulSoup(res.text, 'html.parser')
            count = 0
            for h in soup.select(selector):
                title = h.get_text(" ", strip=True)
                if not VERSION_RE.match(title):
                    continue
                product = name.replace(" Changelog", "")
                version = VERSION_RE.match(title).group(1)
                _record(new_items, prefix + title, name, f"{product} {version}", url,
                        "changelog", parse_date(title, formats))
                count += 1
                if count >= ENTRIES_PER_SOURCE:
                    break
            if not count:
                print(f"Warning: no versions found on {name} (page layout changed?)")
        except Exception as e:
            print(f"Error fetching {name}: {e}")


def check_wp_plugins(new_items):
    for name, slug in WP_PLUGINS.items():
        try:
            res = requests.get("https://api.wordpress.org/plugins/info/1.2/",
                               params={"action": "plugin_information", "slug": slug},
                               headers=HEADERS, timeout=15)
            res.raise_for_status()
            data = res.json()
            link = f"https://wordpress.org/plugins/{slug}/#developers"
            last_updated = parse_date(data.get("last_updated", ""), ["%Y-%m-%d"])
            soup = BeautifulSoup(data.get("sections", {}).get("changelog", ""), "html.parser")
            count = 0
            for h in soup.find_all(["h4", "h3"]):
                m = VERSION_RE.match(h.get_text(" ", strip=True))
                if not m:
                    continue
                version = m.group(1)
                # The date is usually in the heading or the paragraph right after it.
                nxt = h.find_next_sibling()
                context = h.get_text(" ") + " " + (nxt.get_text(" ") if nxt and nxt.name == "p" else "")
                published = parse_date(context, ["%Y-%m-%d", "%b %d %Y", "%B %d %Y", "%d %B %Y", "%d.%m.%Y"])
                if not published and version == data.get("version"):
                    published = last_updated
                _record(new_items, f"wporg_{slug}_{version}", f"{name} (WordPress.org)",
                        f"{name} {version}", link, "release", published)
                count += 1
                if count >= ENTRIES_PER_SOURCE:
                    break
        except Exception as e:
            print(f"Error fetching {name} from WordPress.org: {e}")


def check_html_sources():
    new_items = []
    check_changelogs(new_items)
    check_wp_plugins(new_items)
    return new_items
