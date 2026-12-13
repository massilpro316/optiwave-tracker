# Optiwave Tracker

Checks WordPress, WP Rocket, FlyingPress, LiteSpeed, NitroPack, Perfmatters, SiteGround Optimizer, W3 Total Cache and WP Fastest Cache every hour, then tells you what was published.

- **Dashboard** (`web.py`): last published items in small cards, filtered by source or brand.
- **Browser notifications** (`push.py`): delivered even when the dashboard is closed. Click the bell, then "Turn on notifications", on each device.
- **Instant emails** (`main.py`): sent when something new is found.
- **Daily email report** (`report.py`): new items plus the last item from each source, with links to read them.

## Setup

```bash
python3 -m venv venv
venv/bin/pip install -r requirements.txt
```

Create `.env`:

```env
SMTP_SERVER=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASS=your_gmail_app_password
TO_EMAIL=you@gmail.com
SITE_URL=https://your-domain.example
ADMIN_PASSWORD=choose_a_password
SECRET_KEY=a_long_random_string
```

`SMTP_PASS` is a Gmail App Password (Google Account > Security > 2-Step Verification > App passwords). Without it, mail goes through the local mail server and Gmail usually rejects it.

## Run

```bash
venv/bin/python main.py     # hourly worker
venv/bin/python web.py      # dashboard on 127.0.0.1:8502
venv/bin/python report.py   # send the daily report now; schedule it with cron or a systemd timer
```

Browser notifications need HTTPS. Their signing key, `vapid_private.pem`, is created on first use: keep it private and keep it across updates, because replacing it disconnects subscribed devices. On iPhone, add the dashboard to the Home Screen first.
