import schedule
import time
from database import init_db
from rss_tracker import check_rss_feeds
from html_tracker import check_html_sources
from email_notifier import send_email_alert
from push import notify

def run_tracking_cycle():
    print("Running tracking cycle...")
    all_new_items = []
    
    # Run RSS Agents
    print("Checking RSS feeds (Blogs, Repos, GitHub)...")
    rss_items = check_rss_feeds()
    all_new_items.extend(rss_items)
    
    # Run HTML Scraping Agents
    print("Checking HTML changelogs (WP Rocket, FlyingPress, Perfmatters)...")
    html_items = check_html_sources()
    all_new_items.extend(html_items)
    
    # Notify if new items
    if all_new_items:
        print(f"Found {len(all_new_items)} new updates. Sending notifications...")
        send_email_alert(all_new_items)
        try:
            notify(all_new_items)
        except Exception as e:
            print(f"Push notifications failed: {e}")
    else:
        print("No new updates found.")

if __name__ == "__main__":
    print("Optiwave Tracker starting up...", flush=True)
    init_db()

    # Run once immediately to populate the database
    run_tracking_cycle()
    
    # Schedule to run every hour
    schedule.every(1).hours.do(run_tracking_cycle)
    
    print("\nScheduler running. Checking for updates every 1 hour...")
    while True:
        schedule.run_pending()
        time.sleep(60)
