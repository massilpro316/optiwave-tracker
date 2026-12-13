"""Daily full report. Run by the opti-report systemd timer, or by hand:

    venv/bin/python report.py            # send to all daily-report recipients
    venv/bin/python report.py a@b.com    # send only to the given address(es)
"""
import sys
from datetime import datetime, timezone

from database import connect, get_recipients, init_db, log_email
from email_notifier import items_html, items_text, send_mail, transport_name, wrap_html

SELECT = ("SELECT source_name AS source, title, link, kind, published_at, timestamp AS detected_at "
          "FROM seen_items")


def build_report():
    with connect() as conn:
        new = [dict(r) for r in conn.execute(
            SELECT + " WHERE timestamp >= datetime('now', '-1 day') ORDER BY timestamp DESC")]
        # Latest item per source, by publish date when known.
        latest = [dict(r) for r in conn.execute(
            SELECT + " s WHERE rowid = (SELECT rowid FROM seen_items i WHERE i.source_name = s.source_name "
            "ORDER BY COALESCE(i.published_at, i.timestamp) DESC LIMIT 1) "
            "ORDER BY COALESCE(published_at, timestamp) DESC")]
    return new, latest


def send_report(recipients=None, kind="daily"):
    init_db()
    recipients = recipients or get_recipients("daily")
    if not recipients:
        print("No daily-report recipients configured.")
        return False, "no recipients"
    new, latest = build_report()
    today = datetime.now(timezone.utc).strftime("%d %b %Y")
    subject = f"Optiwave daily report · {today} · {len(new)} new"
    intro = f"{len(new)} new in the last 24 hours. Use the links to read each one."
    html_body = wrap_html(f"Daily report — {today}", intro, [
        ("New in the last 24 hours", items_html(new)),
        ("Last published by each source", items_html(latest)),
    ])
    text = (f"Optiwave daily report — {today}\n{intro}\n\nNEW IN THE LAST 24 HOURS\n\n"
            + (items_text(new) or "Nothing new.\n\n") + "LAST PUBLISHED BY EACH SOURCE\n\n" + items_text(latest))
    try:
        send_mail(recipients, subject, text, html_body)
        status = "sent via " + transport_name()
        log_email(kind, recipients, len(new), status)
        print(f"Report {status} to {', '.join(recipients)}")
        return True, status
    except Exception as e:
        log_email(kind, recipients, len(new), f"failed: {e}")
        print(f"Report failed: {e}")
        return False, str(e)


if __name__ == "__main__":
    ok, _ = send_report(sys.argv[1:] or None, kind="daily" if len(sys.argv) == 1 else "manual")
    sys.exit(0 if ok else 1)
