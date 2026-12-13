"""Web Push notifications: delivered to subscribed browsers even when the dashboard is closed."""
import base64
import json
import os
from urllib.parse import urlparse

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid
from pywebpush import WebPushException, webpush

from database import connect

KEY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "vapid_private.pem")
SITE_URL = os.getenv("SITE_URL", "https://opti.massil.dev")
MAX_SUBSCRIPTIONS = 200
MAX_SINGLE = 4  # more new items than this in one cycle become a single summary notification

# The server POSTs to subscription endpoints, so only accept the real browser push services.
PUSH_HOSTS = ("fcm.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
PUSH_SUFFIXES = (".push.services.mozilla.com", ".notify.windows.com", ".push.apple.com")


def _vapid():
    if not os.path.exists(KEY_PATH):
        key = Vapid()
        key.generate_keys()
        fd = os.open(KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(key.private_pem())
    return Vapid.from_file(KEY_PATH)


def public_key():
    raw = _vapid().public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def valid_endpoint(url):
    try:
        u = urlparse(url)
        host = u.hostname or ""
        return (u.scheme == "https" and u.port in (None, 443) and not u.username
                and (host in PUSH_HOSTS or host.endswith(PUSH_SUFFIXES)))
    except ValueError:
        return False


def subscribe(sub):
    """Store a browser PushSubscription. Returns an error message, or None when saved."""
    keys = sub.get("keys") if isinstance(sub, dict) else None
    if not isinstance(keys, dict):
        return "Invalid subscription"
    endpoint, p256dh, auth = sub.get("endpoint"), keys.get("p256dh"), keys.get("auth")
    if not all(isinstance(v, str) and 0 < len(v) < 2000 for v in (endpoint, p256dh, auth)):
        return "Invalid subscription"
    if not valid_endpoint(endpoint):
        return "Unsupported push service"
    with connect() as conn:
        known = conn.execute("SELECT 1 FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone()
        total = conn.execute("SELECT COUNT(*) FROM push_subscriptions").fetchone()[0]
        if not known and total >= MAX_SUBSCRIPTIONS:
            return "Too many subscribed devices"
        conn.execute("INSERT OR REPLACE INTO push_subscriptions (endpoint, p256dh, auth) VALUES (?, ?, ?)",
                     (endpoint, p256dh, auth))
    return None


def unsubscribe(endpoint):
    with connect() as conn:
        conn.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))


def _send(row, payload):
    try:
        webpush({"endpoint": row["endpoint"], "keys": {"p256dh": row["p256dh"], "auth": row["auth"]}},
                data=json.dumps(payload), vapid_private_key=_vapid(),
                vapid_claims={"sub": SITE_URL}, ttl=86400, timeout=15)
        return True
    except WebPushException as ex:
        code = ex.response.status_code if ex.response is not None else None
        if code in (404, 410):  # the browser dropped this subscription
            unsubscribe(row["endpoint"])
        else:
            print(f"Push failed ({code}) for {urlparse(row['endpoint']).hostname}")
    except Exception as ex:
        print(f"Push failed for {urlparse(row['endpoint']).hostname}: {type(ex).__name__}")
    return False


def build_payloads(items):
    if len(items) <= MAX_SINGLE:
        return [{"title": it["source"], "body": it["title"], "url": it.get("link") or SITE_URL} for it in items]
    body = "\n".join(f"{it['source']}: {it['title']}" for it in items[:3])
    return [{"title": f"{len(items)} new updates", "body": f"{body}\n+{len(items) - 3} more", "url": SITE_URL}]


def notify(items):
    """Send new items to every subscribed device. Never raises for a single bad device."""
    with connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM push_subscriptions")]
    if not rows or not items:
        return 0
    payloads = build_payloads(items)
    # A list, not a generator: every payload must be sent even if an earlier one fails.
    delivered = sum(any([_send(row, p) for p in payloads]) for row in rows)
    print(f"Push sent to {delivered} of {len(rows)} device(s).")
    return delivered


def send_welcome(endpoint):
    with connect() as conn:
        row = conn.execute("SELECT * FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone()
    return bool(row) and _send(dict(row), {
        "title": "Notifications are on", "body": "You will be alerted when something new is published.",
        "url": SITE_URL})
