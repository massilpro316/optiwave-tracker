import html
import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.utils import formataddr, make_msgid

from dotenv import load_dotenv

from database import get_recipients, log_email

load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

SMTP_SERVER = os.getenv("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
# Without Gmail credentials, mail goes through the server's own Postfix.
MAIL_FROM = os.getenv("MAIL_FROM") or SMTP_USER or "opti@massil.dev"
SITE_URL = os.getenv("SITE_URL", "https://opti.massil.dev")


def transport_name():
    return f"Gmail SMTP ({SMTP_USER})" if SMTP_USER and SMTP_PASS else "local Postfix — delivery not confirmed, Gmail usually rejects it"


def send_mail(recipients, subject, text_body, html_body):
    msg = MIMEMultipart("alternative")
    msg["From"] = formataddr(("Optiwave Tracker", MAIL_FROM))
    msg["To"] = ", ".join(recipients)
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=MAIL_FROM.split("@")[-1])
    msg.attach(MIMEText(text_body, "plain", "utf-8"))
    msg.attach(MIMEText(html_body, "html", "utf-8"))

    if SMTP_USER and SMTP_PASS:
        with smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=30) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
    else:
        with smtplib.SMTP("127.0.0.1", 25, timeout=30) as server:
            server.send_message(msg)


def _date(value):
    return (value or "")[:10] or "unknown"


def read_label(item):
    return {"blog": "Read article", "changelog": "Read changelog",
            "release": "View release"}.get(item.get("kind"), "Read more")


def items_html(items):
    rows = []
    for it in items:
        link = html.escape(it.get("link") or SITE_URL, True)
        rows.append(
            '<tr><td style="padding:10px 12px;border-bottom:1px solid #e3e8f2;">'
            f'<div style="font-size:12px;color:#2457d6;font-weight:600;">{html.escape(it["source"])}</div>'
            f'<a href="{link}" style="color:#0f1b33;font-weight:600;'
            f'text-decoration:none;font-size:15px;">{html.escape(it["title"])}</a>'
            f'<div style="font-size:12px;color:#5b6780;margin-top:3px;">Published {_date(it.get("published_at"))}'
            f'</div><a href="{link}" style="display:inline-block;margin-top:8px;padding:6px 12px;background:#2457d6;'
            f'color:#fff;font-size:13px;font-weight:600;text-decoration:none;border-radius:4px;">'
            f'{read_label(it)} &rarr;</a></td></tr>')
    return "".join(rows)


def wrap_html(heading, intro, sections):
    body = "".join(
        f'<h2 style="font-size:15px;color:#0f1b33;margin:24px 0 8px;">{html.escape(title)}</h2>'
        f'<table width="100%" cellspacing="0" cellpadding="0" style="background:#fff;border:1px solid #e3e8f2;'
        f'border-radius:4px;">{rows or "<tr><td style=padding:12px;color:#5b6780>Nothing new.</td></tr>"}</table>'
        for title, rows in sections)
    return (f'<div style="background:#f3f6fb;padding:24px;font-family:Arial,sans-serif;">'
            f'<div style="max-width:640px;margin:0 auto;">'
            f'<div style="background:#2457d6;color:#fff;padding:18px 20px;border-radius:4px;">'
            f'<div style="font-size:20px;font-weight:700;">{html.escape(heading)}</div>'
            f'<div style="font-size:13px;opacity:.85;margin-top:4px;">{html.escape(intro)}</div></div>'
            f'{body}<p style="font-size:12px;color:#5b6780;margin-top:24px;">'
            f'<a href="{SITE_URL}" style="color:#2457d6;">Open the dashboard</a> · '
            f'manage recipients in <a href="{SITE_URL}/settings" style="color:#2457d6;">Settings</a></p>'
            f'</div></div>')


def items_text(items):
    return "".join(f"[{it['source']}] {it['title']}\n  Published {_date(it.get('published_at'))}"
                   f"\n  {read_label(it)}: {it.get('link') or SITE_URL}\n\n"
                   for it in items)


def send_email_alert(items):
    """Instant alert for items found in this tracking cycle."""
    if not items:
        return
    for it in items:
        print(f"[{it['source']}] {it['title']} - {it.get('link')}")
    recipients = get_recipients("instant")
    if not recipients:
        print("No instant-alert recipients configured; skipping email.")
        return
    subject = f"Optiwave Tracker: {len(items)} new competitor update{'s' if len(items) != 1 else ''}"
    html_body = wrap_html("New competitor updates", f"{len(items)} new item(s) detected just now.",
                          [("New updates", items_html(items))])
    try:
        send_mail(recipients, subject, "New updates detected:\n\n" + items_text(items), html_body)
        log_email("instant", recipients, len(items), "sent via " + transport_name())
        print(f"Sent alert with {len(items)} updates to {', '.join(recipients)}.")
    except Exception as e:
        log_email("instant", recipients, len(items), f"failed: {e}")
        print(f"Failed to send email: {e}")
