import requests
from bs4 import BeautifulSoup
from database import is_seen, mark_as_seen

def check_html_sources():
    new_items = []
    
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'}

    # 1. FlyingPress Changelog
    try:
        res = requests.get("https://flyingpress.com/changelog/", headers=headers, timeout=10)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            for h2 in soup.find_all(['h2', 'h3']):
                title = h2.get_text().strip()
                if title:
                    item_id = f"flyingpress_changelog_{title}"
                    if not is_seen(item_id):
                        new_items.append({
                            "source": "FlyingPress Changelog",
                            "title": f"Update: {title}",
                            "link": "https://flyingpress.com/changelog/"
                        })
                        mark_as_seen(item_id, "FlyingPress Changelog", title)
                    break # Only get the latest one
    except Exception as e:
        print(f"Error fetching FlyingPress: {e}")

    # 2. WP Rocket Changelog
    try:
        res = requests.get("https://wp-rocket.me/changelog/", headers=headers, timeout=10)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            first_version = soup.find(['h3', 'h2'])
            if first_version:
                title = first_version.get_text().strip()
                item_id = f"wprocket_changelog_{title}"
                if not is_seen(item_id):
                    new_items.append({
                        "source": "WP Rocket Changelog",
                        "title": f"Update: {title}",
                        "link": "https://wp-rocket.me/changelog/"
                    })
                    mark_as_seen(item_id, "WP Rocket Changelog", title)
    except Exception as e:
        print(f"Error fetching WP Rocket: {e}")

    # 3. Perfmatters Changelog
    try:
        res = requests.get("https://perfmatters.io/changelog/", headers=headers, timeout=10)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, 'html.parser')
            first_version = soup.find(['h2', 'h3'])
            if first_version:
                title = first_version.get_text().strip()
                item_id = f"perfmatters_changelog_{title}"
                if not is_seen(item_id):
                    new_items.append({
                        "source": "Perfmatters Changelog",
                        "title": f"Update: {title}",
                        "link": "https://perfmatters.io/changelog/"
                    })
                    mark_as_seen(item_id, "Perfmatters Changelog", title)
    except Exception as e:
        print(f"Error fetching Perfmatters: {e}")

    return new_items
